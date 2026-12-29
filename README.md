# pyzaptec

An asynchronous Python client for the Zaptec EV charging cloud API.

`pyzaptec` discovers the installations and chargers available to a Zaptec
Portal account, converts API values into Python attributes, and provides methods
for polling and controlling supported devices.

## Features

- Discover installations, charger hierarchies, and account-level data.
- Poll charger state and installation, charger, and firmware information.
- Start, stop, resume, authorize, restart, and upgrade chargers.
- Read charging status, current, voltage, power, energy, sessions, and device state.
- Set available current for an entire installation or for individual phases.
- Configure supported charger settings and switching from three-phase to one-phase charging.
- Receive live charger updates through Azure Service Bus where available.
- Receive decoded and normalized API values as in-place Python objects.

Confirmed to work with:

- Zaptec Go
- Zaptec Go 2
- Zaptec Home
- Zaptec PRO

Device support depends on the charger model and account privileges. Access to
installation-level controls requires the required owner or service privileges
in Zaptec Portal.

> [!NOTE]
> This is an independent, community-driven project. It is not affiliated with,
> authorized, maintained, sponsored, or endorsed by Zaptec AS or its affiliates.

## Origin and attribution

`pyzaptec` originated from the Zaptec API access library developed by
[Hellowlol](https://github.com/hellowlol) in the
[original Zaptec Home Assistant integration](https://github.com/custom-components/zaptec).
The library was separated from the integration so it can be used independently
of Home Assistant. `pyzaptec` was extracted from the Zaptec HA integration
by [sveinse](https://github.com/sveinse) .

## API Fair Use policy

`pyzaptec` uses the official Zaptec cloud API and should be used only according
to the [Zaptec API Fair Use policy](https://docs.zaptec.com/docs/api-fair-use-policy)
and the [official API reference](https://api.zaptec.com/help/index.html).

The application using this package is responsible for compliance. This includes:

- Polling only for data needed by the application.
- Avoiding unnecessary, redundant, or simultaneous polling.
- Using exponential backoff and the package's built-in transient-error retries.
- Handling HTTP 429 responses and respecting `Retry-After` where provided.
- Securing Portal credentials and access tokens.
- Using undocumented endpoints only where explicitly necessary and accepting
  that they may change or stop working.

Do not increase polling rates merely to make API state appear immediately.
Use event streams or state checks after actions where possible, and spread
scheduled polls for many accounts or chargers.

## Requirements

- Python 3.14.2 or newer
- A Zaptec Portal account with access to the relevant installations and chargers

## Installation

```bash
pip install pyzaptec
```

## Quick start

```python
import asyncio

from pyzaptec import AuthenticationError, Zaptec


async def main() -> None:
    async with Zaptec("username", "password") as zaptec:
        try:
            await zaptec.login()
            await zaptec.build()
        except AuthenticationError as err:
            print(f"Authentication failed: {err}")
            return

        await zaptec.poll(info=True, state=True)

        for installation in zaptec.installations:
            print(installation.name)

            for charger in installation.chargers:
                print(
                    charger.name,
                    charger.get("charger_operation_mode"),
                    charger.is_charging(),
                )


asyncio.run(main())
```

`login()` authenticates and obtains an access token. `build()` loads the API
constants and discovers installations and chargers. `poll()` refreshes object
data from the API.

The context manager closes an HTTP session created internally by `Zaptec`.
If you provide your own `aiohttp.ClientSession`, the context manager does not
close it.

## Object model

### `Zaptec`

`Zaptec` is the account-level client and a read-only mapping of registered
object IDs:

```python
await zaptec.build()

zaptec.installations  # Iterable[Installation]
zaptec.chargers       # Iterable[Charger]
zaptec.objects()      # Iterable[ZaptecBase]

charger = zaptec["charger-id"]
```

Key methods:

- `await zaptec.login()` authenticates or refreshes the access token.
- `await zaptec.build()` discovers and builds the installation hierarchy.
- `await zaptec.poll(...)` polls one or more registered objects.
- `await zaptec.request(url, method="get", data=None, params=None, base_url=...)`
  sends a REST request using the authenticated client.

`is_built` indicates whether `build()` has completed.

### `Installation`

An `Installation` represents a site and contains one or more chargers.
Circuits are used internally to build the hierarchy but are not represented as
Python objects.

```python
for installation in zaptec.installations:
    print(installation.id)
    print(installation.name)

    for charger in installation.chargers:
        print(charger.id)
```

### `Charger`

A `Charger` represents one EV charge point.

```python
charger = next(iter(zaptec.chargers))

print(charger.id)
print(charger.name)
print(charger.model)
print(charger.is_charging())
print(charger.asdict())
```

Objects inherit `Mapping[str, TValue]`. Attributes returned by the API are
normalized to snake_case and can be read with `charger["ChargerOperationMode"]`,
`charger["charger_operation_mode"]`, or `charger.get("charger_operation_mode")`.
Use `asdict()` to get the normalized attribute dictionary.

## Polling

`poll()` updates the existing objects in place. Polling is not automatic;
applications must schedule it and remain within the Zaptec API Fair Use policy.

The following scheme is suitable for most applications and separates
frequently changing charger state from less volatile account and device data:

| Task | Suggested interval | Example call |
| --- | --- | --- |
| Account and hierarchy discovery | Once after login, then daily | `await zaptec.build()` |
| Charger state while idle | 10 minutes | `await zaptec.poll(charger_ids, state=True)` |
| Charger state while charging | 1 minute | `await zaptec.poll(charger_ids, state=True)` |
| Installation and charger information | 1 hour | `await zaptec.poll(ids, info=True)` |
| Firmware information | Daily | `await zaptec.poll(installation_ids, firmware=True)` |

The attributes `firmware_current_version`, `firmware_available_version` and
`firmware_update_to_date` are normally set, but can be `None` in the rare case
that the API omits a field.

Keep the polling categories separate so a frequent state poll does not
refetch static information. For example:

```python
# Run once after login and periodically once per day.
await zaptec.build()

# Run every 10 minutes, or every minute when charger.is_charging().
await zaptec.poll(
    {charger.id for charger in zaptec.chargers},
    state=True,
)

# Run once per hour.
await zaptec.poll(
    {obj.id for obj in zaptec.objects()},
    info=True,
)

# Run once per day for installations.
await zaptec.poll(
    {installation.id for installation in zaptec.installations},
    firmware=True,
)
```

Do not poll a `Charger` object's `info` endpoint and a `Charger` object's
`state` endpoint through separate account-wide requests unless needed. The
`objs` argument limits `poll()` to the requested object IDs. Use one state
task for active charger IDs and one information task for installation or
charger IDs.

The active interval depends on the cached state. Switch a charger from 10-minute
to 1-minute polling when `is_charging()` becomes true, and return to
10-minute polling when it becomes false. Live state streams can also reduce
polling; stream updates for `ChargerOperationMode` and session changes are
normally followed by a short state refresh to collect observations that are
not included in every stream event.

After sending a command or changing a setting, poll in short verification
stages rather than continuously. A reasonable sequence is 2, 7, and 15 seconds
for a charger, or 2 and 7 seconds for an installation:

```python
import asyncio

await charger.command("stop_charging_final")

previous_delay = 0
for delay in (2, 7, 15):
    await asyncio.sleep(delay - previous_delay)
    await charger.poll_state()
    previous_delay = delay
```

This verification sequence should replace the normal state poll for that
device for a short period, not run in addition to it. Cancel an existing
post-command sequence before starting another for the same object.

## Charger commands

Send an approved command name or numeric command ID:

```python
await charger.command("stop_charging_final")
await charger.command("resume_charging")
await charger.command("restart_charger")
await charger.command("upgrade_firmware")
```

Command names can be given in snake_case or as the API name, such as
`StopChargingFinal`. `is_command_valid()` accepts the same commands. It checks
that the charger type supports the command and, for commands with state
constraints, the locally cached charger state:

```python
if charger.is_command_valid("stop_charging_final"):
    await charger.command("stop_charging_final")
```

Passing `raise_value_error_if_invalid=True` raises `ValueError` instead of
returning `False`.

`resume_charging` is only valid when the charger is already paused with a final
stop active. It does not override another cause of a stopped charge, such as a
zero-current limit or a vehicle schedule.

`command()` raises `ValueError` for commands that the charger type does not
support.

## Charger settings

Set one or more supported charger settings with
`charger.set_settings({...})`:

```python
await charger.set_settings({
    "maxChargeCurrent": 16,
})
```

Supported keys are:

- `maxChargeCurrent`
- `maxChargePhases`
- `minChargeCurrent`
- `offlineChargeCurrent`
- `offlineChargePhase`
- `meterValueInterval`

Unknown keys raise `ValueError`. So does a `minChargeCurrent` below 6 A or above
the maximum charge current. A limit you don't pass is taken from the charger's
last known value.

The minimum and maximum values for a specific installation or charger must
also be constrained by the charger and electrical installation configuration.

## Installation current limits

Set the available current for all phases with one call:

```python
await installation.set_limit_current(availableCurrent=16)
```

Set all three phases individually:

```python
await installation.set_limit_current(
    availableCurrentPhase1=16,
    availableCurrentPhase2=16,
    availableCurrentPhase3=16,
)
```

Use either `availableCurrent` or all three phase arguments. Mixing the forms,
omitting a phase, using values outside `0` to the installation maximum, or
passing unknown arguments raises `ValueError` or `TypeError`.

For chargers that support switching between three-phase and one-phase charging:

```python
await installation.set_three_to_one_phase_switch_current(20)
```

The value is measured in amperes. A value of `0` forces three-phase charging;
`32` forces one-phase charging. Values from `1` to `31` set the automatic
switchover threshold.

## Archived sessions

`get_archived_sessions()` yields the completed charge sessions of a charger,
oldest first. It requests more pages from Zaptec when needed:

```python
async for session in charger.get_archived_sessions(from_time=start, to_time=end):
    print(session["id"], session["startDateTime"])
```

The time window filters on session end time. Use timezone-aware datetimes. By
default, `to_time` is now and `from_time` is 30 days before `to_time`.

The account needs the Owner role on the charger. Without it, the loop raises
`InsufficientRoleError`, or `RequestError` with `error_code` 403 if the role
isn't known yet because the charger hasn't been polled.

## Authorization and local settings

These methods use non-standard or undocumented Zaptec endpoints:

```python
await charger.command("authorize_charge")
await charger.authorize_charge()
await charger.set_permanent_cable_lock(True)
await charger.set_hmi_brightness(50)
```

- `authorize_charge()` is valid only for installations using native
  authentication.
- `set_permanent_cable_lock()` changes the cable lock behavior.
- `set_hmi_brightness()` sets the charger HMI brightness.

These calls can change or disappear without warning if Zaptec changes the
underlying endpoint.

## Live updates

An installation can start an Azure Service Bus live stream:

```python
async def on_update(data: dict) -> None:
    print(data)


task = await installation.stream(cb=on_update)
```

The stream receives decoded live messages and updates the cached
`Charger` objects before invoking `cb`. Calling `stream()` again replaces the
existing stream by cancelling it first.

Stop the stream and its background task with:

```python
await installation.cancel_stream()
```

The stream API obtains connection details from Zaptec and requires access to
the installation. Some accounts or installations may receive HTTP 403. Live
stream support should be optional in applications; polling remains the portable
fallback.

`live_stream_connection_details()` and `stream_main()` are lower-level APIs.
The stream is marked as deprecated by the underlying Zaptec endpoint.

## Raw requests

Use `request()` for an API endpoint not covered by a convenience method:

```python
result = await zaptec.request("chargers")
result = await zaptec.request(
    "chargers/charger-id/update",
    method="post",
    data={"maxChargeCurrent": 16},
)
```

For full URLs, pass `base_url=...`. JSON responses are returned as decoded
Python objects. HTTP 201 and 204 responses return raw response bytes.

The client validates successful JSON responses with the bundled Pydantic
schemas. The account access token is refreshed and the original request retried
when Zaptec returns HTTP 401.

## Constants

`build()` initializes the global `ZCONST` mapping:

```python
from pyzaptec import ZCONST

command_id = ZCONST.command_ids()["stop_charging_final"]
observation_name = ZCONST.observation_names()[507]
device_types = ZCONST.device_types_list
```

Some IDs have a different meaning per charger type. Pass the device type to get
the names for a specific charger:

```python
names = ZCONST.observation_names(charger["device_type"])
```

The constants contain API enums, observation and setting IDs, command mappings,
and charger model prefixes. Use `ZCONST` before `build()` is not useful because
the mappings are populated by `build()`.

## Errors

All package-specific exceptions inherit from `ZaptecApiError`:

- `AuthenticationError`: username/password authentication failed, or an API
  request returned HTTP 401 on its final attempt.
- `RequestError`: HTTP error response. Check `error_code`. On HTTP 500,
  `zaptec_code` and `zaptec_details` hold Zaptec's own error code and reason, if sent.
- `RequestConnectionError`: connection failure after retries.
- `RequestTimeoutError`: request timeout after retries.
- `RequestRetryError`: retries exhausted without a final HTTP error.
- `RequestDataError`: invalid or undecodable JSON, or Pydantic validation failure.
- `InsufficientRoleError`: the account lacks the Owner or Service role for a write,
  or the Owner role for reading archived sessions.

```python
from pyzaptec import RequestError, ZaptecApiError

try:
    await charger.command("restart_charger")
except RequestError as err:
    print(err.error_code)
except ZaptecApiError as err:
    print(err)
```

GET requests with HTTP 500 are retried. POST and PUT requests with HTTP 500
raise immediately. HTTP 429, 502, 503, and 504 are retried regardless of
method. Requests are also limited to 10 requests per one-second period.

## Logging and redaction

The client enables log redaction by default:

```python
zaptec = Zaptec(
    "username",
    "password",
    redact_logs=True,
)
```

Set `redact_logs=False` only when running in a trusted environment where
identifiers and account data may be logged. The redactor replaces known
identifiers and sensitive fields and can be inspected with:

```python
print(zaptec.redact.dumps())
```

`show_all_updates=True` enables debug logs for API values that are unchanged.

## Development

Clone the repository and install development dependencies:

```bash
git clone https://github.com/ha-zaptec-community/pyzaptec.git
cd pyzaptec
pip install -e ".[dev]"
pytest
```

See [DEVELOPMENT.md](DEVELOPMENT.md) for the repository workflow.

## License

See [LICENSE](LICENSE).
