# Changelog

## Next version

- **minor**: Raise `AuthenticationError` instead of `RequestRetryError` when
  an API request ends with HTTP 401 after retries.
- **minor**: Raise the new `InsufficientRoleError` before a write if the account
  lacks the Owner or Service role. It is not a `RequestError`, so code that
  catches `RequestError` for HTTP 403 must also catch this (#11).
- **minor**: Export `has_write_role()` (#11).
- **patch**: `ZCONST.type_user_roles()` returns the roles in a stable order (#11).
- **minor**: `Charger.set_settings()` raises `ValueError` when
  `minChargeCurrent` is below 6 A or above the maximum charge current (#14).
- **patch**: `Charger.set_settings()` stores accepted current limits right away,
  instead of at the next poll (#14).
- **minor**: `RequestError` has `zaptec_code` and `zaptec_details` with Zaptec's
  own error code and reason, if sent (#10).
- **minor**: Add `ZCONST.type_error_code()` to look up the name of an error
  code (#10).
- **minor**: Change the logger to `pyzaptec` (instead of `pyzaptec.api`) (#7)
- **patch**: Fix int(None) crash in is_command_valid when FinalStopActive is
  missing (#6)⁠
- **patch**: Keep the available firmware info when the API omits some of the
  fields. Missing fields are set to `None`, and a warning naming them is logged
  once per charger (#5).
- **patch**: `is_command_valid()` no longer raises `TypeError` when
  `FinalStopActive` is missing. The charger is treated as not paused (#5).
- **minor**: `is_command_valid()` also accepts numeric command IDs, such as
  `506`. (#15)
- **patch**: `Charger.command()` and `is_command_valid()` also check the charger
  state when the command is given as an API name (`StopChargingFinal`) or a
  numeric ID. Previously only snake_case names were checked. (#15)
- **patch**: The tests also run in the dev container shared with the
  integration (#23).
- **patch**: Tests that need a Zaptec login are skipped by default. Use
  `pytest --api` to run them (#28).
- **patch**: Fix all mypy errors. CI now fails on new ones (#25).
- **minor**: Add `Charger.get_archived_sessions()` to iterate over completed
  charge sessions. Requires the Owner role (#12).
- **minor**: `Zaptec.request()` accepts query parameters with `params` (#12).
- **major**: Remove `ZCONST.observations`, `ZCONST.commands`, `ZCONST.settings`,
  `ZCONST.get_remap()` and `ZCONST.update_ids_from_schema()`. Use
  `ZCONST.observation_names()`, `ZCONST.command_names()` and
  `ZCONST.command_ids()`, which take an optional device type (#16).
- **patch**: Observations get the right name when an account has several charger
  types (#16).
- **minor**: `Charger.command()` raises `ValueError` for commands that the
  charger type does not support, and `is_command_valid()` returns `False`
  (#16).
- **minor**: `Redactor.redact_statelist()` has an optional `device_type` (#16).
- **patch**: Redact OCPP and webhook credentials, the contact email and the
  Zaptec Sense PIN code (#17).
- **patch**: Redact new sensitive values in the stream log, and fields given by
  attribute name, as in `asdict()` (#17).
- **patch**: Redacted numbers of up to 6 digits, such as PINs, are no longer
  replaced inside longer numbers or words (#17).
- **major / breaking**: Use Zaptec's PascalCase for all attributes and commands.
  Remove the usage of snake_case attributes and the `to_under()` converter.
  This breaks existing clients. (#24)

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
