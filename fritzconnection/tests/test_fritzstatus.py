from unittest.mock import Mock

import pytest

from ..lib.fritzstatus import FritzStatus

CURRENT_USER_RIGHTS = (
    "<rights>"
    "<path>BoxAdmin</path><access>readwrite</access>"
    "<path>Phone</path><access>readwrite</access>"
    "<path>Dial</path><access>readwrite</access>"
    "<path>NAS</path><access>none</access>"
    "<path>HomeAuto</path><access>read</access>"
    "<path>App</path><access>readwrite</access>"
    "</rights>"
)

EXPECTED_CURRENT_USER_RIGHTS = {
    "BoxAdmin": "readwrite",
    "Phone": "readwrite",
    "Dial": "readwrite",
    "NAS": "none",
    "HomeAuto": "read",
    "App": "readwrite",
}


@pytest.mark.parametrize(
    "user_rights, expected_result", [
        ("", {}),
        ("<rights></rights>", {}),
        ("<rights/>", {}),
        (CURRENT_USER_RIGHTS, EXPECTED_CURRENT_USER_RIGHTS),
        ("<rights><access>none</access></rights>", {}),
    ]
)
def test_get_current_user_rights(user_rights, expected_result):
    fc = Mock()
    fc.call_action.return_value = {
        "NewX_AVM-DE_CurrentUsername": "homeassistant",
        "NewX_AVM-DE_CurrentUserRights": user_rights,
    }
    result = FritzStatus(fc=fc).get_current_user_rights()
    fc.call_action.assert_called_once_with(
        "LANConfigSecurity1", "X_AVM-DE_GetCurrentUser"
    )
    assert result == expected_result
