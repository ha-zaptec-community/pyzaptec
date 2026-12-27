# Development

This document describes how to develop and test `pyzaptec`.

## Project structure

- `src/pyzaptec/` contains the package implementation.
- `tests/` contains unit and live-API tests.
- `scripts/lint` runs formatting and lint checks.
- `scripts/test` runs pytest and generates coverage reports.

The package has no integration-framework dependencies. API access code and
package data types belong in `src/pyzaptec/`; framework-specific adapters belong
in applications that consume `pyzaptec`.

## Setup

The package requires Python 3.14.2 or newer.

```bash
git clone https://github.com/ha-zaptec-community/pyzaptec.git
cd pyzaptec
uv sync --extra dev
```

## Test and lint

Run all tests:

```bash
./scripts/test
```

Skip tests that require live Zaptec credentials:

```bash
./scripts/test --skip-api
```

Run linting and formatting:

```bash
./scripts/lint
```

To check without modifying files:

```bash
./scripts/lint ci
```

The test command generates `htmlcov/` and `coverage.xml`. These generated
reports are not required package sources.

## Logging

The package uses Python logging. Useful API diagnostics are enabled by the
debug flags in `src/pyzaptec/api.py`:

- `DEBUG_API_CALLS` logs requests and responses.
- `DEBUG_API_DATA` logs verbose request data and headers.
- `DEBUG_API_EXCEPTIONS` logs unexpected API responses and exceptions.

Keep log redaction enabled unless API output is examined in a trusted,
controlled environment. Do not publish logs or redaction databases containing
account identifiers, charger identifiers, names, or credentials.

## API behavior

The Zaptec API relies on a constants response to map enum names and numeric
IDs. `Zaptec.build()` downloads that response and initializes `ZCONST`.
For diagnostics, the constants can also be exported directly:

```python
import asyncio
import json

from pyzaptec import Zaptec

async def main():
    # No username and password is needed to download the constants
    async with Zaptec("", "") as zaptec:
        with open("constants.json", "w") as fp:
            json.dump(await zaptec.request("constants"), fp, indent=2)

asyncio.run(main())
```

When changing API mappings or response conversion, add focused tests for:

- New observation, setting, or command IDs.
- Missing, null, or changed API values.
- Retry and authentication behavior.
- Response validation.
- Redaction of sensitive values.
