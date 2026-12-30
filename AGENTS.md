# Repository Instructions

This repository contains `pyzaptec`, an asynchronous Python client for the
Zaptec cloud API.

## Scope

- The package must remain independent of application frameworks.
- Public APIs belong in `src/pyzaptec/` and must be exported from
  `src/pyzaptec/__init__.py` when intentionally package-facing.
- Follow Zaptec API and Fair Use constraints. Do not add polling rates or
  undocumented endpoints unless the implementation and requirement are clear.
- Preserve compatibility with the minimum Python version declared in
  `pyproject.toml`.

## General guidance

- Read `DEVELOPMENT.md` before development or testing.
- Keep changes small and focused.
- Add or update tests for behavior changes.
- Do not log credentials, access tokens, or sensitive API identifiers.
- Human contributors remain responsible for reviewing, understanding, and
  explaining every change before submission.
- Pay attention to the version and documentation requirements. Implement or
  remind the user if its missing.

## Development commands

- Use `uv run python` to run Python in the project environment.
- Use `uv run pytest` to run tests.
- Use `./scripts/lint ci` to verify formatting and linting without edits.
- Tests that need a Zaptec login are skipped by default. Only run them (`--api`)
  when the user asks for it.

## Python conventions

- Add type annotations to test function parameters.
- Prefer concrete types and existing package types over `Any`.
- Use direct key access when a data contract requires a key.
- Keep comments concise and explain non-obvious constraints or API behavior.
