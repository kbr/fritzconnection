from unittest.mock import Mock

import pytest

from ..lib.fritzcall import FritzCall

DEFLECTION_0 = (
    "<Item>"
    "<DeflectionId>0</DeflectionId>"
    "<Enable>1</Enable>"
    "<Type>fromAll</Type>"
    "<Number></Number>"
    "<DeflectionToNumber>+1234657890</DeflectionToNumber>"
    "<Mode>eImmediately</Mode>"
    "<Outgoing></Outgoing>"
    "<PhonebookID></PhonebookID>"
    "</Item>"
)

DEFLECTION_1 = (
    "<Item>"
    "<DeflectionId>1</DeflectionId>"
    "<Enable>0</Enable>"
    "<Type>fromNumber</Type>"
    "<Number>0301234567</Number>"
    "<DeflectionToNumber>0309876543</DeflectionToNumber>"
    "<Mode>eNoAnswer</Mode>"
    "<Outgoing>SIP0</Outgoing>"
    "<PhonebookID>0</PhonebookID>"
    "</Item>"
)

EXPECTED_DEFLECTION_0 = {
    'DeflectionId': '0',
    'Enable': '1',
    'Type': 'fromAll',
    'Number': '',
    'DeflectionToNumber': '+1234657890',
    'Mode': 'eImmediately',
    'Outgoing': '',
    'PhonebookID': '',
}

EXPECTED_DEFLECTION_1 = {
    'DeflectionId': '1',
    'Enable': '0',
    'Type': 'fromNumber',
    'Number': '0301234567',
    'DeflectionToNumber': '0309876543',
    'Mode': 'eNoAnswer',
    'Outgoing': 'SIP0',
    'PhonebookID': '0',
}


@pytest.mark.parametrize(
    "deflection_list, expected_result", [
        ("", []),
        ("<List></List>", []),
        ("<List/>", []),
        (f"<List>{DEFLECTION_0}</List>", [EXPECTED_DEFLECTION_0]),
        (
            f"<List>{DEFLECTION_0}{DEFLECTION_1}</List>",
            [EXPECTED_DEFLECTION_0, EXPECTED_DEFLECTION_1]
        ),
    ]
)
def test_get_deflections(deflection_list, expected_result):
    fc = Mock()
    fc.call_action.return_value = {'NewDeflectionList': deflection_list}
    result = FritzCall(fc=fc).get_deflections()
    fc.call_action.assert_called_once_with('X_AVM-DE_OnTel1', 'GetDeflections')
    assert result == expected_result
