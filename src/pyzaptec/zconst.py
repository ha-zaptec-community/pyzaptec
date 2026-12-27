"""Main API for Zaptec."""

from __future__ import annotations

from collections import UserDict
import json
from typing import Any, ClassVar, Literal, get_args

from pyzaptec.utils import to_under

type CommandType = Literal[
    "RestartCharger",
    "UpgradeFirmware",
    "StopChargingFinal",
    "ResumeCharging",
    "DeauthorizeAndStop",
    "AuthorizeCharge",  # Not official command; provided by pyzaptec
]
"""Approved API commands."""


#
# Helper wrapper for reading constants from the API
#
class ZConst(UserDict):
    """Zaptec constants wrapper class.

    This class contains a collection of attributes and methods which contain
    the constants from the Zaptec API. These constants are typically enums and
    mappings for various attributes in the API.
    """

    update_params: ClassVar[list[str]] = [
        "maxChargeCurrent",
        "maxChargePhases",
        "minChargeCurrent",
        "offlineChargeCurrent",
        "offlineChargePhase",
        "meterValueInterval",
    ]
    """Valid parameters for charger settings (`chargers/{id}/update`)."""

    # Copied from the Zaptec API documentation
    # https://docs.zaptec.com/docs/identify-device-types
    charger_models: ClassVar[dict[str, set[str]]] = {
        "Zaptec Pro": {"ZCS", "ZPR", "ZCH", "ZPG"},
        "Zaptec Go": {"ZAP", "ZGB", "ZAG"},
        "Zaptec Go2": {"GPN", "GPG"},
        "Zaptec Sense": {"APH", "APG", "APM"},
    }
    """Mapping of charger models to device serial number prefixes."""

    #
    # ID LOOKUPS
    # The same id can have different names on different device types. The device
    # type is either its name ("Apollo") or its number (4).
    #
    def _schema_ids(self, key: str, device_type: str | int | None) -> dict[str, int] | None:
        """Return the name to id mapping from the schema of the device type, if any."""
        if device_type is None:
            return None
        for name, schema in self.get("Schema", {}).items():
            if str(device_type) in (name, str(schema.get("DeviceType"))):
                return schema.get(key)
        return None

    def observation_names(self, device_type: str | int | None = None) -> dict[int, str]:
        """Return a mapping of observation id to name.

        Ids that are missing from the schema of the device type get their name
        from the global list.
        """
        names = {v: k for k, v in self.get("Observations", {}).items()}
        own = self._schema_ids("ObservationIds", device_type) or {}
        names.update({v: k for k, v in own.items()})
        return names

    def command_names(self, device_type: str | int | None = None) -> dict[int, str]:
        """Return a mapping of command id to name.

        Only contains the commands of the device type. The global list is used
        if the device type is unknown.
        """
        own = self._schema_ids("CommandIds", device_type)
        commands = self.get("Commands", {}) if own is None else own
        return {v: k for k, v in commands.items()}

    def command_ids(self, device_type: str | int | None = None) -> dict[str, int]:
        """Return a mapping of snake_case command name to id.

        Contains the same commands as `command_names()`. The names in
        `CommandType` can always be used for the commands the device type
        supports, e.g. `restart_charger` where the schema calls it `Restart`.
        """
        names = self.command_names(device_type)
        common = self.get("Commands", {})
        ids = {
            to_under(name): common[name]
            for name in get_args(CommandType.__value__)
            if common.get(name) in names
        }
        ids.update({to_under(name): cmdid for cmdid, name in names.items()})
        return ids

    #
    # DATA EXTRACTION
    #
    @property
    def charger_operation_modes_list(self) -> list[str]:
        """Return a list of all charger operation modes."""
        return list(self.get("ChargerOperationModes", {}))

    @property
    def device_types_list(self) -> list[str]:
        """Return a list of all device types."""
        return list(self.get("DeviceTypes", {}))

    @property
    def installation_authentication_type_list(self) -> list[str]:
        """Return a list of all installation authentication types."""
        return list(self.get("InstallationAuthenticationType", {}))

    @property
    def installation_types_list(self) -> list[str]:
        """Return a list of all installation types."""
        return list(self.get("InstallationTypes", {}))

    @property
    def network_types_list(self) -> list[str]:
        """Return a list of all electrical network types."""
        return list(self.get("NetworkTypes", {}))

    @property
    def serial_to_model(self) -> dict[str, str]:
        """Return a mapping of serial number prefixes to charger models."""
        return {
            prefix: model
            for model, prefixes in self.charger_models.items()
            for prefix in prefixes
        }

    #
    # ATTRIBUTE TYPE CONVERTERS
    # Want these to be methods so they can be used for type convertions of
    # attributes in the API responses.
    #
    def type_authentication_type(self, val: int) -> str:
        """Convert the authentication type to a string."""
        modes = {str(v): k for k, v in self.get("InstallationAuthenticationType", {}).items()}
        return modes.get(str(val), str(val))

    def type_completed_session(self, val: str) -> dict[str, Any]:
        """Convert the CompletedSession to a dict."""
        data = json.loads(val)
        if "SignedSession" in data:
            data["SignedSession"] = self.type_ocmf(data["SignedSession"])
        return data

    def type_device_type(self, val: int) -> str:
        """Convert the device type to a string."""
        modes = {str(v): k for k, v in self.get("DeviceTypes", {}).items()}
        return modes.get(str(val), str(val))

    def type_error_code(self, val: int) -> str:
        """Convert the error code to a string."""
        codes = {str(v): k for k, v in self.get("ErrorCodes", {}).items()}
        return codes.get(str(val), str(val))

    def type_installation_type(self, val: int) -> str:
        """Convert the installation type to a string."""
        modes = {
            str(v.get("Id")): v.get("Name") for v in self.get("InstallationTypes", {}).values()
        }
        return modes.get(str(val), str(val))

    def type_network_type(self, val: int) -> str:
        """Convert the network type to a string."""
        modes = {str(v): k for k, v in self.get("NetworkTypes", {}).items()}
        return modes.get(str(val), str(val))

    def type_ocmf(self, data: str) -> dict[str, Any]:
        """Open Charge Metering Format (OCMF) type."""
        # https://github.com/SAFE-eV/OCMF-Open-Charge-Metering-Format/blob/master/OCMF-en.md
        if not data:
            return {}
        sects = data.split("|")
        if len(sects) not in (2, 3) or sects[0] != "OCMF":
            raise ValueError(f"Invalid OCMF data: {data}")
        return json.loads(sects[1])

    def type_charger_operation_mode(self, val: int) -> str:
        """Convert the operation mode to a string."""
        modes = {str(v): k for k, v in self.get("ChargerOperationModes", {}).items()}
        return modes.get(str(val), str(val))

    def type_user_roles(self, val: int) -> str:
        """Convert the user roles to a string."""
        if val == 0:
            return "None"
        # v != 0 is needed to avoid the 0 == 0 case leading to None always being included
        # Ordered by bit value, so the rendered string is stable between runs
        roles = sorted(
            (v, k) for k, v in self.get("UserRoles", {}).items() if v != 0 and (v & val) == v
        )
        return ", ".join(role for _, role in roles)


ZCONST = ZConst()
"""Global Zaptec constants instance.

This class contains a collection of attributes and methods mapping various
constants from the Zaptec API. It is initialized when the Zaptec connection is
logged in and build() is called. It can then be used to lookup ids and names for
various attributes in the API. It is global and can be used from anywhere without
the need for a Zaptec instance.
"""
