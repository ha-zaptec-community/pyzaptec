# Changelog

## Next version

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

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
