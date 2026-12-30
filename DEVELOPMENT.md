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


## Versioning

- The project follow [semantic versioning](https://semver.org/). It is important
  that the version reflects the change impact.
- Flag the changelog entry with version change kind (major, minor, patch) so
  its clear what version change will be required when releasing
- Don't update the project version in a feature PR


## Stability

- Consider deprecating a feature and schedule it for later removal. Do so by
  adding the instructions on what to remove in this file and add the info about
  it in the changelog along with a "deprecated" flag.


## Documentation

- Update `CHANGELOG.md` and fill in a short entry of the change under
  "next version".
- Format of changelog entries:
    **flag**: Short change text (#PR)
  Example
    **minor**: Added new option to read the buffer (#12)
- Document both API and behavioral changes.
- Update the main user development manual in `README.md`.


## Setup

The package requires Python 3.14.2 or newer.

```bash
git clone https://github.com/ha-zaptec-community/pyzaptec.git
cd pyzaptec
uv sync --extra dev
```

## Test and lint

Run the tests:

```bash
./scripts/test
```

Tests that log in to Zaptec are skipped by default. To include them, set
`ZAPTEC_USERNAME` and `ZAPTEC_PASSWORD` and use `--api`:

```bash
./scripts/test --api
```

The credentials can also be read from a `.env` file, which git ignores:

```bash
uv run --env-file .env pytest --api
```

CI doesn't run these tests, so run them before each release.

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

Running test and linting directly with `uv run ruff`, `uv run pytest` and
`uv run mypy` can also be used.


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
