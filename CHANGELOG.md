# Changelog

## Next version

- **minor**: `Charger.set_settings()` raises `ValueError` when
  `minChargeCurrent` is below 6 A or above the maximum charge current.
- **patch**: Keep the available firmware info when the API omits some of the
  fields. Missing fields are set to `None`, and a warning naming them is logged
  once per charger.
- **patch**: `is_command_valid()` no longer raises `TypeError` when
  `FinalStopActive` is missing. The charger is treated as not paused.

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
