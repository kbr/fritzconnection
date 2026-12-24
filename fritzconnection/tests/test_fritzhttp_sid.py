"""
Tests for the session id (sid) used by the http-interface.
"""

from contextlib import nullcontext
from http import HTTPStatus
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from requests.adapters import BaseAdapter

from ..core.exceptions import FritzAuthorizationError, FritzHttpInterfaceError
from ..core.fritzconnection import FritzConnection
from ..core.fritzhttp import INVALID_SID, FritzHttp


EXPIRED_SID = "1111111111111111"
VALID_SID = "2222222222222222"
TIMEOUT = 5

# Pages with their status code on an invalid sid. The redirects lead to
# the start page.
PAGES = {
    "/webservices/homeautoswitch.lua": HTTPStatus.FORBIDDEN,
    "/query.lua": HTTPStatus.SEE_OTHER,
    "/found.lua": HTTPStatus.FOUND,
}
MOVED = "/moved.lua"  # always redirects to query.lua
LOGIN_PAGE = "/login.lua"  # always redirects to the start page
LOGIN = "/login_sid.lua"

SESSION_INFO = (
    "<SessionInfo><SID>{}</SID><Challenge>1234abcd</Challenge></SessionInfo>"
)
START_PAGE = "<!DOCTYPE html><html></html>"
CONTENT = "the requested content"


class RouterAdapter(BaseAdapter):
    """
    Transport adapter playing the role of the router. Used with a real
    session, so redirects are handled by `requests` like in production.
    `valid_sid` is the only session id giving access to the content,
    which is the value of the parameter `name`. A login returns
    `new_sid`. With `https_only` all requests get redirected from http
    to https. `check_result` replaces the regular response to the check
    of a sid or is the exception to raise. With `busy` the first request
    for a page fails. The paths of all requests except the redirects to
    https are recorded in `paths`, `logins` is the number of login
    attempts, `check_timeout` the timeout for the check of a sid.
    """
    def __init__(self, valid_sid=VALID_SID, new_sid=VALID_SID,
                 https_only=False, start_page_status=HTTPStatus.OK,
                 check_result=None, busy=False):
        super().__init__()
        self.valid_sid = valid_sid
        self.new_sid = new_sid
        self.https_only = https_only
        self.start_page_status = start_page_status
        self.check_result = check_result
        self.busy = busy
        self.paths = []
        self.logins = 0
        self.check_timeout = None

    def send(self, request, timeout=None, **kwargs):
        """Returns the response for the given request."""
        url = urlsplit(request.url)
        if self.https_only and url.scheme == "http":
            status_code = HTTPStatus.PERMANENT_REDIRECT
            text = url._replace(scheme="https").geturl()
        else:
            self.paths.append(url.path)
            if url.path == LOGIN:
                parameters = parse_qs(request.body or "")
                status_code, text = self.get_session_info(parameters)
                if "sid" in parameters:
                    self.check_timeout = timeout
            elif self.busy:
                self.busy = False
                status_code, text = HTTPStatus.SERVICE_UNAVAILABLE, ""
            else:
                status_code, text = self.get_page(url)
        response = requests.Response()
        response.status_code = status_code
        response.request = request
        response.url = request.url
        response.raw = BytesIO(text.encode())
        if 300 <= status_code < 400:
            response.headers["Location"] = text
        return response

    def get_session_info(self, parameters):
        """
        Returns the status code and the session info: the result of a
        login or of the check of a sid, otherwise just the challenge.
        """
        sid = INVALID_SID
        if "response" in parameters:
            self.logins += 1
            sid = self.new_sid
        elif "sid" in parameters:
            if isinstance(self.check_result, Exception):
                raise self.check_result
            if self.check_result:
                return self.check_result
            if parameters["sid"] == [self.valid_sid]:
                sid = self.valid_sid
        return HTTPStatus.OK, SESSION_INFO.format(sid)

    def get_page(self, url):
        """
        Returns the status code and the content of a page. For redirects
        the content is the new location.
        """
        if url.path == "/":
            return self.start_page_status, START_PAGE
        if url.path == LOGIN_PAGE:
            return HTTPStatus.SEE_OTHER, "/"
        if url.path == MOVED:
            return HTTPStatus.SEE_OTHER, f"/query.lua?{url.query}"
        if url.path not in PAGES:
            return HTTPStatus.NOT_FOUND, ""
        parameters = parse_qs(url.query)
        if parameters.get("sid") == [self.valid_sid]:
            return HTTPStatus.OK, "".join(parameters.get("name", []))
        return PAGES[url.path], "/"


def call_url(router, sid, path):
    """
    Calls `path` on the given RouterAdapter with a FritzHttp instance
    holding the given session id. Returns the response.
    """
    session = requests.Session()
    for prefix in list(session.adapters):
        session.mount(prefix, router)
    fritzhttp = FritzHttp(SimpleNamespace(
        address=FritzConnection.set_protocol("fritz.box", use_tls=False),
        session=session,
        soaper=SimpleNamespace(user=None, password=None),
        timeout=TIMEOUT,
    ))
    fritzhttp.sid = sid
    payload = {"name": CONTENT}
    return fritzhttp.call_url(f"{fritzhttp.router_url}{path}", payload)


@pytest.mark.parametrize("https_only", [False, True])
@pytest.mark.parametrize("path", [*PAGES, MOVED])
def test_call_url_with_valid_sid(path, https_only):
    """
    A valid sid gets used without a check or a new login. Redirects to
    other pages than the start page are followed.
    """
    router = RouterAdapter(https_only=https_only)
    response = call_url(router, VALID_SID, path)
    assert response.text == CONTENT
    assert LOGIN not in router.paths


@pytest.mark.parametrize("https_only", [False, True])
@pytest.mark.parametrize("path", [*PAGES, MOVED])
def test_call_url_renews_expired_sid(path, https_only):
    """
    An expired sid must get renewed by a single login, regardless
    whether the router responds with 403 or redirects to the start page.
    """
    router = RouterAdapter(https_only=https_only)
    response = call_url(router, EXPIRED_SID, path)
    assert response.text == CONTENT
    assert router.paths.count(path) == 2
    assert router.logins == 1


@pytest.mark.parametrize("path", [*PAGES, MOVED])
def test_call_url_without_sid(path):
    """A single login is sufficient if there is no sid so far."""
    router = RouterAdapter()
    response = call_url(router, None, path)
    assert response.text == CONTENT
    assert router.paths[:3] == [LOGIN, LOGIN, path]
    assert router.logins == 1


@pytest.mark.parametrize("sid", [None, EXPIRED_SID, INVALID_SID])
@pytest.mark.parametrize("path", [*PAGES, MOVED])
def test_call_url_with_failed_login(path, sid):
    """
    A failed login must raise an error instead of returning the start
    page and must not get repeated.
    """
    router = RouterAdapter(new_sid=INVALID_SID)
    with pytest.raises(FritzAuthorizationError):
        call_url(router, sid, path)
    assert router.logins == 1


@pytest.mark.parametrize("sid, logins", [(None, 2), (EXPIRED_SID, 1)])
@pytest.mark.parametrize("path", [*PAGES, MOVED])
def test_call_url_without_access(path, sid, logins):
    """If the new sid gets rejected as well, an error must get raised."""
    router = RouterAdapter(valid_sid=None)
    with pytest.raises(FritzAuthorizationError):
        call_url(router, sid, path)
    assert router.paths.count(path) == 2
    assert router.logins == logins


@pytest.mark.parametrize("sid, logins", [
    (None, 2), (EXPIRED_SID, 1), (VALID_SID, 1)
])
@pytest.mark.parametrize("path", [*PAGES, MOVED])
def test_call_url_with_temporary_error(path, sid, logins):
    """A failed request still gets repeated once with a new sid."""
    router = RouterAdapter(busy=True)
    response = call_url(router, sid, path)
    assert response.text == CONTENT
    assert router.paths.count(path) == 2
    assert router.logins == logins


def test_call_url_with_redirect_to_start_page():
    """
    With a valid sid a redirect to the start page is a regular response:
    no new login and no second request.
    """
    router = RouterAdapter()
    response = call_url(router, VALID_SID, LOGIN_PAGE)
    assert response.text == START_PAGE
    assert router.paths == [LOGIN_PAGE, "/", LOGIN]
    assert router.logins == 0
    assert router.check_timeout == TIMEOUT


@pytest.mark.parametrize("path, sid, content", [
    ("/query.lua", EXPIRED_SID, CONTENT),
    (LOGIN_PAGE, EXPIRED_SID, START_PAGE),
    (LOGIN_PAGE, VALID_SID, START_PAGE),
])
@pytest.mark.parametrize("check_result", [
    (HTTPStatus.OK, SESSION_INFO.format("3333333333333333")),
    (HTTPStatus.OK, ""),
    (HTTPStatus.OK, "<SessionInfo/>"),
    (HTTPStatus.OK, "<SessionInfo><SID/></SessionInfo>"),
    (HTTPStatus.SERVICE_UNAVAILABLE, SESSION_INFO.format(EXPIRED_SID)),
    (HTTPStatus.SERVICE_UNAVAILABLE, SESSION_INFO.format(INVALID_SID)),
    requests.ConnectionError(),
    requests.ReadTimeout(),
])
def test_call_url_with_failed_check(check_result, path, sid, content):
    """
    Without an answer by the router the sid gets renewed. The new sid
    comes from a successful login and does not need a confirmation.
    """
    router = RouterAdapter(check_result=check_result)
    response = call_url(router, sid, path)
    assert response.text == content
    assert router.logins == 1


@pytest.mark.parametrize("https_only", [False, True])
@pytest.mark.parametrize("sid", [VALID_SID, INVALID_SID])
def test_call_url_with_start_page(sid, https_only):
    """The start page itself does not need a valid sid."""
    router = RouterAdapter(https_only=https_only)
    response = call_url(router, sid, "/")
    assert response.text == START_PAGE
    assert router.paths == ["/"]


@pytest.mark.parametrize("path, status_code", [
    ("/unknown.lua", "404"),
    ("/query.lua", "503"),
])
def test_call_url_with_other_error(path, status_code):
    """Errors not related to the sid are still reported as before."""
    router = RouterAdapter(
        valid_sid=None, start_page_status=HTTPStatus.SERVICE_UNAVAILABLE
    )
    with pytest.raises(FritzHttpInterfaceError, match=status_code) as error:
        call_url(router, EXPIRED_SID, path)
    assert EXPIRED_SID not in str(error.value)
    assert VALID_SID not in str(error.value)


def test_call_url_does_not_expose_sid():
    """The error message includes the payload but not the sid."""
    response = SimpleNamespace(status_code=HTTPStatus.NOT_FOUND)
    session = SimpleNamespace(get=lambda url, params: nullcontext(response))
    fritzhttp = FritzHttp(SimpleNamespace(session=session))
    fritzhttp.sid = VALID_SID
    fritzhttp._set_sid_from_box = lambda: None
    with pytest.raises(FritzHttpInterfaceError) as error:
        fritzhttp.call_url("http://example.org", {"name": "value"})
    message = str(error.value)
    assert "{'name': 'value'}" in message
    assert VALID_SID not in message
