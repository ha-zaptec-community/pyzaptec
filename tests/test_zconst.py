"""Tests for zaptec/zconst.py."""

import pytest

from pyzaptec.zconst import ZCONST


@pytest.fixture(autouse=True)  # runs for every test
def init_zconst(zaptec_constants: dict) -> None:
    """Initialize the ZCONST instance."""
    ZCONST.clear()
    ZCONST.update(zaptec_constants)


def test_init_zconst(zaptec_constants: dict) -> None:
    """Test the initialization of the ZCONST instance."""
    ZCONST.clear()
    ZCONST.update(zaptec_constants)


def test_charger_operation_modes() -> None:
    """Test the contents of charger_operation_modes_list."""
    assert "Unknown" in ZCONST.charger_operation_modes_list
    assert "Disconnected" in ZCONST.charger_operation_modes_list
    assert "Connected_Requesting" in ZCONST.charger_operation_modes_list
    assert "Connected_Charging" in ZCONST.charger_operation_modes_list
    assert "Connected_Finished" in ZCONST.charger_operation_modes_list
    assert len(ZCONST.charger_operation_modes_list) == 5  # noqa: PLR2004

    assert ZCONST.type_charger_operation_mode(1) == "Disconnected"
    assert ZCONST.type_charger_operation_mode(2) == "Connected_Requesting"
    assert ZCONST.type_charger_operation_mode(3) == "Connected_Charging"
    assert ZCONST.type_charger_operation_mode(5) == "Connected_Finished"


def test_device_types() -> None:
    """Test the contents of device_types_list."""
    assert "Unknown" in ZCONST.device_types_list
    assert "Smart" in ZCONST.device_types_list
    assert "Portable" in ZCONST.device_types_list
    assert "HomeApm" in ZCONST.device_types_list
    assert "Apollo" in ZCONST.device_types_list
    assert "OtherApm" in ZCONST.device_types_list
    assert "GenericApm" in ZCONST.device_types_list
    assert "HanApm" in ZCONST.device_types_list

    assert ZCONST.type_device_type(1) == "Smart"
    assert ZCONST.type_device_type(4) == "Apollo"


def test_user_roles() -> None:
    """Test the user roles conversion."""
    assert ZCONST.type_user_roles(0) == "None"
    assert ZCONST.type_user_roles(1) == "User"
    assert ZCONST.type_user_roles(2) == "Owner"
    assert ZCONST.type_user_roles(3) == "User, Owner"
    assert ZCONST.type_user_roles(4) == "Maintainer"
    assert ZCONST.type_user_roles(5) == "User, Maintainer"
    assert ZCONST.type_user_roles(7) == "User, Owner, Maintainer"


def test_authentication_types() -> None:
    """Test the authentication types."""
    assert "Ocpp" in ZCONST.installation_authentication_type_list
    assert "Native" in ZCONST.installation_authentication_type_list
    assert "WebHooks" in ZCONST.installation_authentication_type_list
    assert "OcppNative" in ZCONST.installation_authentication_type_list

    assert ZCONST.type_authentication_type(2) == "Ocpp"


def test_serial_to_model() -> None:
    """Test the serial to model conversion."""
    assert ZCONST.serial_to_model.get("ZAP000042"[0:3]) == "Zaptec Go"
    assert ZCONST.serial_to_model.get("ZCH314159"[0:3]) == "Zaptec Pro"
    assert ZCONST.serial_to_model.get("GPG271828"[0:3]) == "Zaptec Go2"
    assert ZCONST.serial_to_model.get("APM306090"[0:3]) == "Zaptec Sense"


def test_network_types() -> None:
    """Test the network types."""
    assert "IT_1_Phase" in ZCONST.network_types_list
    assert "IT_3_Phase" in ZCONST.network_types_list
    assert "TN_1_Phase" in ZCONST.network_types_list
    assert "TN_3_Phase" in ZCONST.network_types_list

    assert ZCONST.type_network_type(1) == "IT_1_Phase"
    assert ZCONST.type_network_type(2) == "IT_3_Phase"
    assert ZCONST.type_network_type(3) == "TN_1_Phase"
    assert ZCONST.type_network_type(4) == "TN_3_Phase"


def test_installation_types() -> None:
    """Test the installation types."""
    assert "Pro" in ZCONST.installation_types_list
    assert "Smart" in ZCONST.installation_types_list

    assert ZCONST.type_installation_type(0) == "Pro"
    assert ZCONST.type_installation_type(1) == "Smart"


def test_completed_session() -> None:
    """Test the completed_session conversion."""
    completed_session = (
        r'{"SessionId":"01234567-89ab-cdef-0123-456789abcdef","Energy":27.432,"StartDateTime":'
        r'"2025-08-28T15:02:55.188048Z","EndDateTime":"2025-09-01T10:32:50.517055Z",'
        r'"ReliableClock":true,"StoppedByRFID":false,"AuthenticationCode":"",'
        r'"FirstAuthenticatedDateTime":"","SignedSession":"OCMF|{\"FV\":\"1.0\",\"GI\":'
        r"\"ZAPTEC GO\",\"GS\":\"ZAP000042\",\"GV\":\"2.4.2.4\",\"PG\":\"T1\",\"RD\":[{\"TM\":"
        r"\"2025-08-28T15:02:55,000+00:00 R\",\"TX\":\"B\",\"RV\":1472.07,\"RI\":\"1-0:1.8.0\","
        r"\"RU\":\"kWh\",\"RT\":\"AC\",\"ST\":\"G\"},{\"TM\":\"2025-08-29T12:00:00,000+00:00 R\","
        r"\"TX\":\"T\",\"RV\":1472.29,\"RI\":\"1-0:1.8.0\",\"RU\":\"kWh\",\"RT\":\"AC\",\"ST\":"
        r'\"G\"}]}"}'
    )
    expected_completed_session_dict = {
        "SessionId": "01234567-89ab-cdef-0123-456789abcdef",
        "Energy": 27.432,
        "StartDateTime": "2025-08-28T15:02:55.188048Z",
        "EndDateTime": "2025-09-01T10:32:50.517055Z",
        "ReliableClock": True,
        "StoppedByRFID": False,
        "AuthenticationCode": "",
        "FirstAuthenticatedDateTime": "",
        "SignedSession": {
            "FV": "1.0",
            "GI": "ZAPTEC GO",
            "GS": "ZAP000042",
            "GV": "2.4.2.4",
            "PG": "T1",
            "RD": [
                {
                    "TM": "2025-08-28T15:02:55,000+00:00 R",
                    "TX": "B",
                    "RV": 1472.07,
                    "RI": "1-0:1.8.0",
                    "RU": "kWh",
                    "RT": "AC",
                    "ST": "G",
                },
                {
                    "TM": "2025-08-29T12:00:00,000+00:00 R",
                    "TX": "T",
                    "RV": 1472.29,
                    "RI": "1-0:1.8.0",
                    "RU": "kWh",
                    "RT": "AC",
                    "ST": "G",
                },
            ],
        },
    }
    assert ZCONST.type_completed_session(completed_session) == expected_completed_session_dict


def test_completed_session_corrupted_or_no_signed_session() -> None:
    """Test type conversion for completed_session if there is a corrupted or no signed session."""

    expected_energy = 27.432
    completed_session_signed_is_null = (
        r'{"SessionId":"01234567-89ab-cdef-0123-456789abcdef","Energy":27.432,"StartDateTime":'
        r'"2025-08-28T15:02:55.188048Z","EndDateTime":"2025-09-01T10:32:50.517055Z",'
        r'"ReliableClock":true,"StoppedByRFID":false,"AuthenticationCode":"",'
        r'"FirstAuthenticatedDateTime":"","SignedSession":null}'
    )
    res_signed_is_null = ZCONST.type_completed_session(completed_session_signed_is_null)
    assert res_signed_is_null.get("Energy") == expected_energy

    completed_session_signed_is_empty = (
        r'{"SessionId":"01234567-89ab-cdef-0123-456789abcdef","Energy":27.432,"StartDateTime":'
        r'"2025-08-28T15:02:55.188048Z","EndDateTime":"2025-09-01T10:32:50.517055Z",'
        r'"ReliableClock":true,"StoppedByRFID":false,"AuthenticationCode":"",'
        r'"FirstAuthenticatedDateTime":"","SignedSession":""}'
    )
    res_signed_is_empty = ZCONST.type_completed_session(completed_session_signed_is_empty)
    assert res_signed_is_empty.get("Energy") == expected_energy

    completed_session_no_signed = (
        r'{"SessionId":"01234567-89ab-cdef-0123-456789abcdef","Energy":27.432,"StartDateTime":'
        r'"2025-08-28T15:02:55.188048Z","EndDateTime":"2025-09-01T10:32:50.517055Z",'
        r'"ReliableClock":true,"StoppedByRFID":false,"AuthenticationCode":"",'
        r'"FirstAuthenticatedDateTime":""}'
    )
    res_no_signed = ZCONST.type_completed_session(completed_session_no_signed)
    assert res_no_signed.get("Energy") == expected_energy

    completed_session_signed_invalid_ocmf = (  # OMCF instead of OCMF
        r'{"SessionId":"01234567-89ab-cdef-0123-456789abcdef","Energy":27.432,"StartDateTime":'
        r'"2025-08-28T15:02:55.188048Z","EndDateTime":"2025-09-01T10:32:50.517055Z",'
        r'"ReliableClock":true,"StoppedByRFID":false,"AuthenticationCode":"",'
        r'"FirstAuthenticatedDateTime":"","SignedSession":"OMCF|{\"FV\":\"1.0\",\"GI\":'
        r"\"ZAPTEC GO\",\"GS\":\"ZAP000042\",\"GV\":\"2.4.2.4\",\"PG\":\"T1\",\"RD\":[{\"TM\":"
        r"\"2025-08-28T15:02:55,000+00:00 R\",\"TX\":\"B\",\"RV\":1472.07,\"RI\":\"1-0:1.8.0\","
        r"\"RU\":\"kWh\",\"RT\":\"AC\",\"ST\":\"G\"},{\"TM\":\"2025-08-29T12:00:00,000+00:00 R\","
        r"\"TX\":\"T\",\"RV\":1472.29,\"RI\":\"1-0:1.8.0\",\"RU\":\"kWh\",\"RT\":\"AC\",\"ST\":"
        r'\"G\"}]}"}'
    )
    with pytest.raises(ValueError, match=r"Invalid OCMF data:*"):
        ZCONST.type_completed_session(completed_session_signed_invalid_ocmf)


@pytest.mark.parametrize(
    ("device_type", "name"),
    [
        ("Smart", "TemperatureInternal6"),
        ("Apollo", "TemperatureEMeterPhase1"),
        (4, "TemperatureEMeterPhase1"),
        ("4", "TemperatureEMeterPhase1"),
        ("NewType", "TemperatureInternal6"),
        (None, "TemperatureInternal6"),
    ],
)
def test_observation_names_per_device_type(device_type: str | int | None, name: str) -> None:
    """The same observation id is named by device type, or globally if unknown."""
    assert ZCONST.observation_names(device_type)[202] == name


def test_observation_names_falls_back_to_global_name() -> None:
    """An id missing from the device type's schema gets its global name."""
    assert "MacMain" not in ZCONST["Schema"]["Apollo"]["ObservationIds"]
    assert ZCONST.observation_names("Apollo")[950] == "MacMain"


def test_command_lookups_per_device_type() -> None:
    """A command id and name only resolve to the device type's own command."""
    assert ZCONST.command_names("Smart")[802] == "ResetPlc"
    assert ZCONST.command_names("Apollo")[802] == "SetPulseInterval"

    assert ZCONST.command_ids("Smart")["reset_plc"] == 802  # noqa: PLR2004
    assert "reset_plc" not in ZCONST.command_ids("Apollo")
    assert ZCONST.command_ids()["reset_plc"] == 802  # noqa: PLR2004


@pytest.mark.parametrize("device_type", [None, "Smart", "Apollo", "HomeApm"])
def test_command_ids_has_common_name_for_supported_commands(device_type: str | None) -> None:
    """restart_charger works even where the schema calls the command Restart."""
    assert ZCONST.command_ids(device_type)["restart_charger"] == 102  # noqa: PLR2004


def test_command_ids_excludes_unsupported_common_commands() -> None:
    """A common command is left out if the device type doesn't support it."""
    assert "resume_charging" in ZCONST.command_ids("Apollo")
    assert "resume_charging" not in ZCONST.command_ids("HomeApm")


def test_id_lookups_without_constants() -> None:
    """The lookups are empty before the constants are loaded."""
    ZCONST.clear()
    assert ZCONST.observation_names("Apollo") == {}
    assert ZCONST.command_names("Apollo") == {}
    assert ZCONST.command_ids("Apollo") == {}


def test_error_codes() -> None:
    """Test the error code conversion."""
    assert ZCONST.type_error_code(527) == "NotSupported"
    assert ZCONST.type_error_code(528) == "DeviceCommandRejected"
    assert ZCONST.type_error_code(538) == "OperationFailedDueToChargerState"

    # Unknown codes fall back to the numeric value, like the other type_* lookups.
    assert ZCONST.type_error_code(999999) == "999999"
