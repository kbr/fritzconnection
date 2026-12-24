"""
Tests for the session id (sid) used by the http-interface.
"""

from contextlib import nullcontext
from http import HTTPStatus
from types import SimpleNamespace

import pytest

from ..core.exceptions import FritzHttpInterfaceError
from ..core.fritzhttp import FritzHttp


VALID_SID = "2222222222222222"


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
