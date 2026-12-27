# Changelog

## Next version

- **minor**: `RequestError` has `zaptec_code` and `zaptec_details` with Zaptec's
  own error code and reason, if sent.
- **minor**: Add `ZCONST.type_error_code()` to look up the name of an error code.

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
