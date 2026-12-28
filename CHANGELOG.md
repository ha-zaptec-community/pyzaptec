# Changelog

## Next version

- **minor**: `Charger.set_settings()` raises `ValueError` when
  `minChargeCurrent` is below 6 A or above the maximum charge current.
- **patch**: `Charger.set_settings()` stores accepted current limits right away,
  instead of at the next poll.
- **minor**: `RequestError` has `zaptec_code` and `zaptec_details` with Zaptec's
  own error code and reason, if sent.
- **minor**: Add `ZCONST.type_error_code()` to look up the name of an error code.
- **patch**: Keep the available firmware info when the API omits some of the
  fields. Missing fields are set to `None`, and a warning naming them is logged
  once per charger.
- **patch**: `is_command_valid()` no longer raises `TypeError` when
  `FinalStopActive` is missing. The charger is treated as not paused.
- **minor**: Add `Charger.get_archived_sessions()` to iterate over completed
  charge sessions. Requires the Owner role (#12).
- **minor**: `Zaptec.request()` accepts query parameters with `params` (#12).

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
