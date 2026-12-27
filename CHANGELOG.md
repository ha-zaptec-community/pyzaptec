# Changelog

## Next version

- **minor**: Raise the new `InsufficientRoleError` before a write if the account
  lacks the Owner or Service role. It is not a `RequestError`, so code that
  catches `RequestError` for HTTP 403 must also catch this.
- **minor**: Export `has_write_role()`.
- **patch**: `ZCONST.type_user_roles()` returns the roles in a stable order.

## 0.8.9

Migration from https://github.com/custom-components/zaptec into a separate
package `pyzaptec`. This package only contains the API access parts of the
repo.

## 0.8.8 and below

Before `pyzaptec` became a separate package, the access library was released
as part of the community Zaptec integration.
