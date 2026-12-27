# Changelog

## Next version

- **minor**: Add `Charger.get_archived_sessions()` to fetch completed charge
  sessions. Requires the Owner role.
- **minor**: `Zaptec.request()` accepts query parameters with `params`.

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
