"""Zaptec testing configuration file."""

import asyncio
import os

import pytest

from pyzaptec import Zaptec


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add the option to run the tests that log in to Zaptec."""
    parser.addoption(
        "--api",
        action="store_true",
        help="run the tests that log in to Zaptec (needs ZAPTEC_USERNAME and ZAPTEC_PASSWORD)",
    )


def _get_credential(request: pytest.FixtureRequest, name: str) -> str:
    """Return a credential from env. Skip the test unless --api is given."""
    if not request.config.getoption("--api"):
        pytest.skip("Needs a Zaptec login, use --api to run")
    value = os.environ.get(name)
    if not value:
        pytest.fail(f"--api needs the environment variable {name}", pytrace=False)
    return value


@pytest.fixture(scope="session")
def zaptec_username(request: pytest.FixtureRequest) -> str:
    """Get the Zaptec username. Tests using this only run with --api."""
    return _get_credential(request, "ZAPTEC_USERNAME")


@pytest.fixture(scope="session")
def zaptec_password(request: pytest.FixtureRequest) -> str:
    """Get the Zaptec password. Tests using this only run with --api."""
    return _get_credential(request, "ZAPTEC_PASSWORD")


@pytest.fixture(scope="session")
def zaptec_constants() -> dict:
    """Get latest constants from Zaptec API."""

    async def get_zaptec_constants() -> dict:
        async with Zaptec("N/A", "N/A") as zaptec:
            # the constants API endpoint does not require login
            const: dict = await zaptec.request("constants")
            return const

    return asyncio.run(get_zaptec_constants())
