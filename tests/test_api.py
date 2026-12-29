"""Tests for zaptec/api.py."""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import aiohttp
import pytest

from pyzaptec.api import Charger, Installation, Zaptec, ZaptecBase
from pyzaptec.const import API_RETRIES
from pyzaptec.exceptions import (
    AuthenticationError,
    InsufficientRoleError,
    RequestConnectionError,
    RequestDataError,
    RequestError,
    RequestRetryError,
    RequestTimeoutError,
)
from pyzaptec.redact import Redactor
from pyzaptec.zconst import ZCONST

_LOGGER = logging.getLogger(__name__)

# One retry means the request was attempted twice (one failure, one success).
CALLS_AFTER_ONE_RETRY = 2
# The Retry-After header value (seconds) used in the transient-status tests.
RETRY_AFTER_SECONDS = 2.0


@pytest.mark.asyncio
async def test_api(zaptec_username: str, zaptec_password: str) -> None:
    """
    Test the Zaptec API.

    Does not run when testing in Github actions, since it requires login credentials.
    """

    logging.basicConfig(level=logging.DEBUG)
    logging.getLogger("azure").setLevel(logging.WARNING)

    async with Zaptec(zaptec_username, zaptec_password) as zaptec:
        # Builds the interface.
        await zaptec.login()
        await zaptec.build()
        await zaptec.poll(info=True, state=True, firmware=True)

        # Dump redaction database
        _LOGGER.info("Redaction database:")
        _LOGGER.info(zaptec.redact.dumps())

        # Print all the attributes.
        for obj in zaptec.objects():
            _LOGGER.info(obj.asdict())


@pytest.mark.asyncio
async def test_get_archived_sessions_live(zaptec_username: str, zaptec_password: str) -> None:
    """Fetch a real archived session (manual, skipped in CI).

    A 403 here means the account lacks the Owner role this endpoint requires -
    expected, not a bug.
    """
    async with Zaptec(zaptec_username, zaptec_password) as zaptec:
        await zaptec.login()
        await zaptec.build()
        chargers = list(zaptec.chargers)
        if not chargers:
            pytest.skip("Account has no chargers to test against")

        now = datetime.now(UTC)
        async for session in chargers[0].get_archived_sessions(
            from_time=now - timedelta(days=730)
        ):
            assert "id" in session
            assert "startDateTime" in session
            _LOGGER.info("Sample archived session: %s", session)
            break


# ===========================================================================
#   Offline unit tests (no network / no live login required)
# ===========================================================================
#
# These exercise the pure logic and the request/retry machinery using a fake
# aiohttp ClientSession, so they run without credentials or DNS access.


class FakeResponse:
    """Minimal stand-in for aiohttp.ClientResponse."""

    def __init__(
        self,
        status: int,
        *,
        json_data: object = None,
        read_data: bytes = b"",
        text_data: str = "",
        headers: dict | None = None,
        undecodable: bool = False,
    ) -> None:
        """Store the canned response data."""
        self.status = status
        self._json_data = json_data
        self._read_data = read_data
        self._text_data = text_data
        self._undecodable = undecodable
        self.headers = headers or {}

    async def json(self, content_type: str | None = None) -> object:
        """Return the canned JSON body, or raise if none was configured."""
        if self._json_data is None:
            raise json.JSONDecodeError("no json body", "", 0)
        return self._json_data

    async def read(self) -> bytes:
        """Return the canned raw body."""
        return self._read_data

    async def text(self, errors: str = "strict") -> str:
        """Return the canned text body, honouring aiohttp's `errors` handling."""
        if self._undecodable:
            if errors == "strict":
                raise UnicodeDecodeError("utf-8", bytes([255]), 0, 1, "invalid start byte")
            return "�"
        return self._text_data


class _FakeRequestCM:
    """Async context manager returned by FakeSession.request()."""

    def __init__(
        self, *, response: FakeResponse | None = None, exc: BaseException | None = None
    ) -> None:
        """Store the response to yield, or the exception to raise on enter."""
        self._response = response
        self._exc = exc

    async def __aenter__(self) -> FakeResponse:
        """Raise the configured exception, or return the response."""
        if self._exc is not None:
            raise self._exc
        assert self._response is not None
        return self._response

    async def __aexit__(self, *exc_info: object) -> bool:
        """Never suppress exceptions."""
        return False


class FakeSession:
    """Minimal aiohttp.ClientSession stand-in driven by a list of outcomes.

    Each call to request() consumes the next outcome (a FakeResponse to yield
    or an exception to raise); the last outcome repeats for further calls.
    """

    def __init__(self, outcomes: list[FakeResponse | BaseException]) -> None:
        """Store the sequence of per-call outcomes."""
        self._outcomes = outcomes
        self.calls: list[tuple[str, str, dict]] = []

    def request(self, *, method: str, url: str, **kwargs: object) -> _FakeRequestCM:
        """Record the call and return the matching outcome."""
        idx = len(self.calls)
        self.calls.append((method, url, kwargs))
        outcome = self._outcomes[min(idx, len(self._outcomes) - 1)]
        if isinstance(outcome, BaseException):
            return _FakeRequestCM(exc=outcome)
        return _FakeRequestCM(response=outcome)

    async def close(self) -> None:
        """No-op close."""


def _make_zaptec(
    outcomes: list[FakeResponse | BaseException], **kwargs: object
) -> tuple[Zaptec, FakeSession]:
    """Build a Zaptec client backed by a FakeSession, returning both."""
    session = FakeSession(outcomes)
    zap = Zaptec("user", "pass", client=session, redact_logs=False, **kwargs)
    return zap, session


def _fake_owner() -> SimpleNamespace:
    """Return a stand-in for the `zaptec` owner used by set_attributes."""
    return SimpleNamespace(redact=Redactor(do_redact=False), show_all_updates=False)


# ---------------------------------------------------------------------------
#   Zaptec.request status handling
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_request_ok_returns_json() -> None:
    """A 200 response returns the decoded JSON payload."""
    payload = {"value": "answer"}
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=payload)])
    result = await zap.request("unregistered/url")
    assert result == payload
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_request_passes_params_to_session() -> None:
    """Query params are forwarded to the underlying session.request() call."""
    payload = {"value": "answer"}
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=payload)])
    await zap.request("unregistered/url", params={"Foo": "bar", "PageSize": 200})
    assert session.calls[0][2]["params"] == {"Foo": "bar", "PageSize": 200}


@pytest.mark.asyncio
async def test_request_omits_params_when_not_given() -> None:
    """No params kwarg is passed to session.request() when none are given."""
    payload = {"value": "answer"}
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=payload)])
    await zap.request("unregistered/url")
    assert "params" not in session.calls[0][2]


@pytest.mark.asyncio
async def test_request_no_content_returns_bytes() -> None:
    """A 204/201 response returns the raw body bytes."""
    zap, _ = _make_zaptec([FakeResponse(HTTPStatus.NO_CONTENT, read_data=b"done")])
    result = await zap.request("unregistered/url", method="post")
    assert result == b"done"


@pytest.mark.asyncio
async def test_request_invalid_json_raises_data_error() -> None:
    """A 200 with an undecodable body raises RequestDataError."""
    zap, _ = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=None)])
    with pytest.raises(RequestDataError):
        await zap.request("unregistered/url")


@pytest.mark.asyncio
async def test_request_error_status_raises_with_code() -> None:
    """A non-retryable error status raises RequestError carrying the code."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.NOT_FOUND)])
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url")
    assert excinfo.value.error_code == HTTPStatus.NOT_FOUND
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_request_500_on_post_raises_immediately() -> None:
    """A 500 on a POST is not retried and raises RequestError immediately."""
    zap, session = _make_zaptec(
        [FakeResponse(HTTPStatus.INTERNAL_SERVER_ERROR, text_data="server error")]
    )
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url", method="post")
    assert excinfo.value.error_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_request_500_carries_zaptec_error_code_and_details() -> None:
    """A 500 body with Code/Details exposes both on the raised RequestError."""
    zap, _ = _make_zaptec(
        [
            FakeResponse(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                text_data='{"Code":527,"Details":"Cannot update installation when using APM"}',
            )
        ]
    )
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url", method="post")
    assert excinfo.value.zaptec_code == 527  # noqa: PLR2004
    assert excinfo.value.zaptec_details == "Cannot update installation when using APM"


@pytest.mark.asyncio
async def test_request_500_carries_code_when_details_is_null() -> None:
    """Charger-level 500s send a null Details; the code must still come through."""
    zap, _ = _make_zaptec(
        [
            FakeResponse(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                text_data='{"Code":528,"Details":null,"StackTrace":null}',
            )
        ]
    )
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url", method="post")
    assert excinfo.value.zaptec_code == 528  # noqa: PLR2004
    assert excinfo.value.zaptec_details is None


@pytest.mark.asyncio
async def test_request_500_without_json_body_has_no_zaptec_code() -> None:
    """A non-JSON 500 body leaves the Zaptec code unset instead of raising."""
    zap, _ = _make_zaptec(
        [FakeResponse(HTTPStatus.INTERNAL_SERVER_ERROR, text_data="server error")]
    )
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url", method="post")
    assert excinfo.value.zaptec_code is None
    assert excinfo.value.zaptec_details is None


@pytest.mark.asyncio
async def test_request_500_with_non_object_json_has_no_zaptec_code() -> None:
    """A JSON 500 body that isn't an object leaves the Zaptec fields unset."""
    zap, _ = _make_zaptec([FakeResponse(HTTPStatus.INTERNAL_SERVER_ERROR, text_data="[1, 2]")])
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url", method="post")
    assert excinfo.value.zaptec_code is None
    assert excinfo.value.zaptec_details is None


@pytest.mark.asyncio
async def test_request_500_with_undecodable_body_still_retries_on_get() -> None:
    """An undecodable 500 body must not escape the retry handling on a GET."""
    zap, session = _make_zaptec(
        [FakeResponse(HTTPStatus.INTERNAL_SERVER_ERROR, undecodable=True)], max_time=0.001
    )
    with pytest.raises(RequestRetryError):
        await zap.request("unregistered/url")
    assert len(session.calls) == API_RETRIES


@pytest.mark.asyncio
async def test_request_500_on_get_retries_then_raises_retry_error() -> None:
    """A persistent 500 on a GET is retried until exhaustion (RequestRetryError)."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.INTERNAL_SERVER_ERROR)], max_time=0.001)
    with pytest.raises(RequestRetryError):
        await zap.request("unregistered/url")
    assert len(session.calls) == API_RETRIES


@pytest.mark.asyncio
async def test_request_401_refreshes_token_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 401 triggers a token refresh and the request is retried."""
    payload = {"ok": "yes"}
    zap, _ = _make_zaptec(
        [
            FakeResponse(HTTPStatus.UNAUTHORIZED),
            FakeResponse(HTTPStatus.OK, json_data=payload),
        ]
    )
    refresh = AsyncMock()
    monkeypatch.setattr(zap, "_refresh_token", refresh)

    result = await zap.request("unregistered/url")
    # Reaching the 200 payload after a 401 proves the request was retried.
    assert result == payload
    refresh.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("initial_outcomes", "method"),
    [
        pytest.param([], "get", id="persistent-401-get"),
        pytest.param([], "post", id="persistent-401-post"),
        pytest.param([TimeoutError()], "get", id="timeout-then-401"),
        pytest.param([FakeResponse(HTTPStatus.SERVICE_UNAVAILABLE)], "get", id="503-then-401"),
        pytest.param([FakeResponse(HTTPStatus.INTERNAL_SERVER_ERROR)], "get", id="500-then-401"),
    ],
)
async def test_request_final_401_raises_authentication_error(
    monkeypatch: pytest.MonkeyPatch,
    initial_outcomes: list[FakeResponse | BaseException],
    method: str,
) -> None:
    """A final 401 raises an authentication error without an unused token refresh."""
    zap, session = _make_zaptec(
        [*initial_outcomes, FakeResponse(HTTPStatus.UNAUTHORIZED)], max_time=0.001
    )
    refresh = AsyncMock()
    monkeypatch.setattr(zap, "_refresh_token", refresh)

    with pytest.raises(AuthenticationError):
        await zap.request("unregistered/url", method=method)

    assert len(session.calls) == API_RETRIES
    assert refresh.await_count == API_RETRIES - len(initial_outcomes) - 1


@pytest.mark.asyncio
async def test_request_final_401_after_successful_token_refreshes() -> None:
    """Successful token refreshes do not hide a persistent unauthorized response."""
    outcomes = [
        response
        for _ in range(API_RETRIES - 1)
        for response in (
            FakeResponse(HTTPStatus.UNAUTHORIZED),
            FakeResponse(HTTPStatus.OK, json_data={"access_token": "refreshed"}),
        )
    ]
    zap, session = _make_zaptec(
        [*outcomes, FakeResponse(HTTPStatus.UNAUTHORIZED)], max_time=0.001
    )

    with pytest.raises(AuthenticationError):
        await zap.request("unregistered/url")

    assert [call[0] for call in session.calls] == ["get", "post"] * (API_RETRIES - 1) + ["get"]


@pytest.mark.asyncio
async def test_request_401_token_refresh_failure() -> None:
    """A token refresh failure is propagated without another API request."""
    zap, session = _make_zaptec(
        [
            FakeResponse(HTTPStatus.UNAUTHORIZED),
            FakeResponse(
                HTTPStatus.BAD_REQUEST, json_data={"error_description": "bad credentials"}
            ),
        ],
        max_time=0.001,
    )

    with pytest.raises(AuthenticationError, match="bad credentials"):
        await zap.request("unregistered/url")

    assert [call[0] for call in session.calls] == ["get", "post"]


@pytest.mark.asyncio
async def test_request_401_followed_by_final_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A final timeout is not classified as an authentication error."""
    zap, session = _make_zaptec(
        [*[FakeResponse(HTTPStatus.UNAUTHORIZED)] * (API_RETRIES - 1), TimeoutError()],
        max_time=0.001,
    )
    refresh = AsyncMock()
    monkeypatch.setattr(zap, "_refresh_token", refresh)

    with pytest.raises(RequestTimeoutError):
        await zap.request("unregistered/url")

    assert len(session.calls) == API_RETRIES
    assert refresh.await_count == API_RETRIES - 1


@pytest.mark.asyncio
async def test_request_connection_error_retried_then_raises() -> None:
    """Connection errors are retried and finally raise RequestConnectionError."""
    zap, session = _make_zaptec([aiohttp.ClientConnectionError("boom")], max_time=0.001)
    with pytest.raises(RequestConnectionError):
        await zap.request("unregistered/url")
    assert len(session.calls) == API_RETRIES


@pytest.mark.asyncio
async def test_request_timeout_retried_then_raises() -> None:
    """Timeouts are retried and finally raise RequestTimeoutError."""
    zap, session = _make_zaptec([TimeoutError()], max_time=0.001)
    with pytest.raises(RequestTimeoutError):
        await zap.request("unregistered/url")
    assert len(session.calls) == API_RETRIES


# ---------------------------------------------------------------------------
#   Transient HTTP status retry (429/502/503/504) — issue #392
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status",
    [
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.BAD_GATEWAY,
        HTTPStatus.SERVICE_UNAVAILABLE,
        HTTPStatus.GATEWAY_TIMEOUT,
    ],
)
async def test_request_transient_status_retries_then_succeeds(
    status: HTTPStatus,
) -> None:
    """A transient server status is retried, and a later 200 is returned."""
    payload = {"value": "ok"}
    zap, session = _make_zaptec(
        [FakeResponse(status), FakeResponse(HTTPStatus.OK, json_data=payload)],
        max_time=0.001,
    )
    result = await zap.request("unregistered/url")
    assert result == payload
    assert len(session.calls) == CALLS_AFTER_ONE_RETRY


@pytest.mark.asyncio
async def test_request_transient_status_on_post_retries() -> None:
    """Unlike 500, a transient 503 is retried even for POST (infra-level error)."""
    zap, session = _make_zaptec(
        [
            FakeResponse(HTTPStatus.SERVICE_UNAVAILABLE),
            FakeResponse(HTTPStatus.NO_CONTENT),
        ],
        max_time=0.001,
    )
    result = await zap.request("unregistered/url", method="post")
    assert result == b""
    assert len(session.calls) == CALLS_AFTER_ONE_RETRY


@pytest.mark.asyncio
async def test_request_persistent_503_raises_request_error_with_code() -> None:
    """A persistent 503 is retried to exhaustion, then raises RequestError(503)."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.SERVICE_UNAVAILABLE)], max_time=0.001)
    with pytest.raises(RequestError) as excinfo:
        await zap.request("unregistered/url")
    assert excinfo.value.error_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert len(session.calls) == API_RETRIES


@pytest.mark.asyncio
async def test_refresh_token_retries_transient_then_succeeds() -> None:
    """A transient 503 on the token endpoint is retried instead of failing setup."""
    zap, session = _make_zaptec(
        [
            FakeResponse(HTTPStatus.SERVICE_UNAVAILABLE),
            FakeResponse(HTTPStatus.OK, json_data={"access_token": "abc"}),
        ],
        max_time=0.001,
    )
    await zap.login()
    assert len(session.calls) == CALLS_AFTER_ONE_RETRY
    await zap.request("some/url")
    _, _, kwargs = session.calls[-1]
    assert kwargs["headers"]["Authorization"] == "Bearer abc"


@pytest.mark.asyncio
async def test_refresh_token_persistent_503_raises_request_error() -> None:
    """A persistent 503 on the token endpoint eventually raises RequestError(503)."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.SERVICE_UNAVAILABLE)], max_time=0.001)
    with pytest.raises(RequestError) as excinfo:
        await zap.login()
    assert excinfo.value.error_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert len(session.calls) == API_RETRIES


@pytest.mark.asyncio
async def test_retry_after_header_is_honored(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Retry-After header sets the next backoff delay for a transient status."""
    sleep = AsyncMock()
    monkeypatch.setattr("pyzaptec.api.asyncio.sleep", sleep)
    zap, _ = _make_zaptec(
        [
            FakeResponse(HTTPStatus.SERVICE_UNAVAILABLE, headers={"Retry-After": "2"}),
            FakeResponse(HTTPStatus.OK, json_data={"ok": True}),
        ],
    )
    await zap.request("unregistered/url")
    slept = [call.args[0] for call in sleep.await_args_list]
    assert RETRY_AFTER_SECONDS in slept


# ---------------------------------------------------------------------------
#   ZaptecBase.state_to_attrs
# ---------------------------------------------------------------------------


def test_state_to_attrs_maps_and_prefers_value() -> None:
    """Values are mapped via keydict; `Value` wins over `ValueAsString`."""
    keydict = {"1": "current", "2": "voltage"}
    data = [
        {"StateId": "1", "ValueAsString": "10"},
        {"StateId": "2", "Value": "230", "ValueAsString": "ignored"},
    ]
    out = ZaptecBase.state_to_attrs(data, "StateId", keydict)
    assert out == {"current": "10", "voltage": "230"}


def test_state_to_attrs_unknown_key_uses_fallback_name() -> None:
    """A StateId missing from keydict falls back to '<key> <id>'."""
    out = ZaptecBase.state_to_attrs([{"StateId": "99", "Value": "x"}], "StateId", {})
    assert out == {"StateId 99": "x"}


def test_state_to_attrs_skips_missing_key_and_missing_value() -> None:
    """Entries without the key, or without any value, are skipped."""
    data = [
        {"NoStateId": "1", "Value": "x"},  # missing key -> skipped
        {"StateId": "1"},  # no Value/ValueAsString -> skipped
    ]
    out = ZaptecBase.state_to_attrs(data, "StateId", {"1": "current"})
    assert out == {}


def test_state_to_attrs_clears_session_observation_without_value() -> None:
    """A session observation sent without a value clears the attribute.

    Zaptec signals "no session" by sending SessionIdentifier (721) and
    ChargerCurrentUserUuid (722) with no ValueAsString at all, rather than
    with an empty value.
    """
    data = [{"StateId": 721}, {"StateId": 722}]
    keydict = {721: "SessionIdentifier", 722: "ChargerCurrentUserUuid"}
    out = ZaptecBase.state_to_attrs(data, "StateId", keydict)
    assert out == {"SessionIdentifier": "", "ChargerCurrentUserUuid": ""}


def test_state_to_attrs_excludes() -> None:
    """Excluded ids are dropped."""
    data = [
        {"StateId": "1", "Value": "a"},
        {"StateId": "2", "Value": "b"},
    ]
    out = ZaptecBase.state_to_attrs(data, "StateId", {"1": "one", "2": "two"}, excludes={"2"})
    assert out == {"one": "a"}


def test_state_to_attrs_duplicate_last_wins() -> None:
    """When two entries map to the same attribute, the last one wins."""
    data = [
        {"StateId": "1", "Value": "first"},
        {"StateId": "1", "Value": "second"},
    ]
    out = ZaptecBase.state_to_attrs(data, "StateId", {"1": "current"})
    assert out == {"current": "second"}


# ---------------------------------------------------------------------------
#   ZaptecBase.set_attributes type conversion
# ---------------------------------------------------------------------------


def test_set_attributes_applies_type_conversion() -> None:
    """Known attributes are converted per ATTR_TYPES; keys become snake_case."""
    chg = Charger(
        {"ChargerMaxCurrent": "16", "IsOnline": "true", "Name": "Garage"}, _fake_owner()
    )
    assert chg["ChargerMaxCurrent"] == float("16")
    assert chg["IsOnline"] is True
    assert chg["Name"] == "Garage"


def test_set_attributes_unknown_key_passthrough() -> None:
    """Unknown attributes are stored unchanged under a snake_case key."""
    chg = Charger({"SomeUnknownKey": "value"}, _fake_owner())
    assert chg["SomeUnknownKey"] == "value"
    assert "some_unknown_key" in chg.asdict()


def test_set_attributes_conversion_failure_falls_back_to_raw() -> None:
    """A failing type conversion keeps the raw value instead of raising."""
    chg = Charger({"ChargerMaxCurrent": "not-a-number"}, _fake_owner())
    assert chg["ChargerMaxCurrent"] == "not-a-number"


def test_set_attributes_updates_existing_value() -> None:
    """Re-setting an attribute overwrites the previous value."""
    chg = Charger({"ChargerMaxCurrent": "16"}, _fake_owner())
    chg.set_attributes({"ChargerMaxCurrent": "32"})
    assert chg["ChargerMaxCurrent"] == float("32")


# ---------------------------------------------------------------------------
#   Charger.is_command_valid
# ---------------------------------------------------------------------------


def _charger_with_state(
    *, operation_mode: str | None = None, final_stop_active: str | None = None
) -> Charger:
    """Build a Charger carrying the state attributes is_command_valid reads."""
    data: dict[str, str] = {"Id": "chg-1"}
    if operation_mode is not None:
        data["ChargerOperationMode"] = operation_mode
    if final_stop_active is not None:
        data["FinalStopActive"] = final_stop_active
    return Charger(data, _fake_owner())


@pytest.fixture
def command_constants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Load the commands used by the is_command_valid tests."""
    commands = {"RestartCharger": 102, "StopChargingFinal": 506, "ResumeCharging": 507}
    monkeypatch.setitem(ZCONST, "Commands", commands)


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_unrelated_command_needs_no_state() -> None:
    """Supported commands other than resume/stop are valid in any state."""
    chg = _charger_with_state()
    assert chg.is_command_valid("restart_charger", raise_value_error_if_invalid=True) is True


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_resume_when_paused_is_valid() -> None:
    """Resume is allowed only when the charger is paused."""
    chg = _charger_with_state(operation_mode="Connected_Finished", final_stop_active="1")
    assert chg.is_command_valid("resume_charging") is True


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_resume_when_not_paused_is_invalid() -> None:
    """Resume is rejected when not paused, and raises when requested."""
    chg = _charger_with_state(operation_mode="Connected_Charging", final_stop_active="0")
    assert chg.is_command_valid("resume_charging") is False
    with pytest.raises(ValueError, match="not paused"):
        chg.is_command_valid("resume_charging", raise_value_error_if_invalid=True)


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_stop_when_paused_is_invalid() -> None:
    """Stop/pause is rejected when already paused."""
    chg = _charger_with_state(operation_mode="Connected_Finished", final_stop_active="1")
    assert chg.is_command_valid("stop_charging_final") is False


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_stop_when_disconnected_is_invalid() -> None:
    """Stop/pause is rejected when disconnected."""
    chg = _charger_with_state(operation_mode="Disconnected", final_stop_active="0")
    assert chg.is_command_valid("stop_charging_final") is False


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_stop_when_charging_is_valid() -> None:
    """Stop/pause is allowed while actively charging."""
    chg = _charger_with_state(operation_mode="Connected_Charging", final_stop_active="0")
    assert chg.is_command_valid("stop_charging_final") is True


@pytest.mark.usefixtures("command_constants")
def test_is_command_valid_missing_final_stop_is_not_paused() -> None:
    """A missing FinalStopActive is treated as not paused instead of raising (custom-components/zaptec#458)."""
    chg = _charger_with_state(operation_mode="Connected_Finished")
    assert chg.is_command_valid("resume_charging") is False
    assert chg.is_command_valid("stop_charging_final") is True


# ---------------------------------------------------------------------------
#   Installation.stream_update routing
# ---------------------------------------------------------------------------


def _installation_with_charger() -> tuple[Installation, Charger]:
    """Build an installation owning a single charger spy."""
    owner = _fake_owner()
    inst = Installation({"Id": "inst-1"}, owner)
    charger = Charger({"Id": "chg-1"}, owner)
    charger.set_attributes = Mock()  # spy on the routed update
    inst.chargers = [charger]
    return inst, charger


def test_stream_update_routes_to_matching_charger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A message with a known ChargerId updates that charger."""
    # The constants are loaded by build(); inject them for this offline test.
    monkeypatch.setitem(ZCONST, "Observations", {"current": 1})
    inst, charger = _installation_with_charger()
    inst.stream_update({"ChargerId": "chg-1", "StateId": 1, "ValueAsString": "5"})
    charger.set_attributes.assert_called_once_with({"current": "5"})


def test_stream_log_redacts_secrets(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A secret is redacted in the log the first time it is streamed."""
    monkeypatch.setattr(ZCONST, "data", {})
    owner = SimpleNamespace(redact=Redactor(do_redact=True), show_all_updates=False)
    inst = Installation({"Id": "inst-1"}, owner)
    with caplog.at_level(logging.DEBUG, logger="pyzaptec"):
        inst._stream_log({"StateId": 863, "ValueAsString": "my_secret"})  # noqa: SLF001
        inst._stream_log({"StateId": 1, "ValueAsString": "my_value"})  # noqa: SLF001
    assert "863 (OcppNativeAuthorizationKey)" in caplog.text
    assert "my_secret" not in caplog.text
    assert "my_value" in caplog.text


@pytest.mark.asyncio
async def test_poll_state_log_redacts_secrets_without_constants(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Secrets are redacted in the log if the constants don't name them."""
    monkeypatch.setattr(ZCONST, "data", {})
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    state = [
        {"StateId": 863, "ValueAsString": "my_secret"},
        {"StateId": 1140, "ValueAsString": "4321"},
    ]
    zap, _ = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=state)])
    zap.redact = Redactor(do_redact=True)
    charger = Charger({"Id": "chg-1"}, zap)
    with caplog.at_level(logging.DEBUG, logger="pyzaptec"):
        await charger.poll_state()
    assert "state_id 863" in caplog.text
    assert "my_secret" not in caplog.text
    assert "4321" not in caplog.text


def test_stream_update_unknown_charger_is_ignored() -> None:
    """A message for an unknown charger does not update anything."""
    inst, charger = _installation_with_charger()
    inst.stream_update({"ChargerId": "other", "StateId": "1", "ValueAsString": "5"})
    charger.set_attributes.assert_not_called()


def test_stream_update_missing_charger_id_is_ignored() -> None:
    """A message without a ChargerId is ignored."""
    inst, charger = _installation_with_charger()
    inst.stream_update({"StateId": "1", "ValueAsString": "5"})
    charger.set_attributes.assert_not_called()


def test_stream_update_zero_guid_is_ignored() -> None:
    """The all-zero charger id is explicitly ignored."""
    inst, charger = _installation_with_charger()
    inst.stream_update({"ChargerId": "00000000-0000-0000-0000-000000000000"})
    charger.set_attributes.assert_not_called()


# ---------------------------------------------------------------------------
#   Installation.stream_main error propagation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stream_main_propagates_non_forbidden_error() -> None:
    """A non-403 error fetching stream connection details now propagates (issue #417)."""
    inst = Installation({"Id": "inst-1"}, _fake_owner())
    inst.live_stream_connection_details = AsyncMock(  # type: ignore[method-assign]
        side_effect=RequestError("server error", HTTPStatus.BAD_GATEWAY)
    )
    with pytest.raises(RequestError):
        await inst.stream_main()


@pytest.mark.asyncio
async def test_stream_main_forbidden_returns_none() -> None:
    """A 403 fetching stream connection details still returns cleanly."""
    inst = Installation({"Id": "inst-1"}, _fake_owner())
    inst.live_stream_connection_details = AsyncMock(  # type: ignore[method-assign]
        side_effect=RequestError("no access", HTTPStatus.FORBIDDEN)
    )
    result = await inst.stream_main()
    assert result is None


# ---------------------------------------------------------------------------
#   Zaptec mapping / registry + poll dispatch
# ---------------------------------------------------------------------------


def test_zaptec_register_and_contains() -> None:
    """register/unregister and __contains__ handle both ids and objects."""
    zap, _ = _make_zaptec([])
    charger = Charger({"Id": "c1"}, zap)

    zap.register("c1", charger)
    assert "c1" in zap  # by id (str)
    assert charger in zap  # by object (ZaptecBase branch)
    assert "nope" not in zap
    assert object() not in zap  # arbitrary object -> not present

    zap.unregister("c1")
    assert "c1" not in zap


def test_zaptec_register_duplicate_raises() -> None:
    """Registering the same id twice raises."""
    zap, _ = _make_zaptec([])
    charger = Charger({"Id": "c1"}, zap)
    zap.register("c1", charger)
    with pytest.raises(ValueError, match="already registered"):
        zap.register("c1", charger)


def test_zaptec_qual_id_unknown_returns_id() -> None:
    """qual_id returns the raw id for an unknown object."""
    zap, _ = _make_zaptec([])
    assert zap.qual_id("missing-id") == "missing-id"


@pytest.mark.asyncio
async def test_poll_dispatches_info_and_state() -> None:
    """poll() calls poll_info/poll_state on the selected objects."""
    zap, _ = _make_zaptec([])
    obj = Mock()
    obj.poll_info = AsyncMock()
    obj.poll_state = AsyncMock()
    zap.register("x", obj)

    await zap.poll(["x"], info=True, state=True)
    obj.poll_info.assert_awaited_once()
    obj.poll_state.assert_awaited_once()


@pytest.mark.asyncio
async def test_poll_unknown_object_raises() -> None:
    """poll() raises for an unregistered object id."""
    zap, _ = _make_zaptec([])
    with pytest.raises(ValueError, match="not found"):
        await zap.poll(["missing"])


# ---------------------------------------------------------------------------
#   Charger command / settings wrappers
# ---------------------------------------------------------------------------


def _charger_with_session(
    outcomes: list[FakeResponse | BaseException],
) -> tuple[Charger, FakeSession]:
    """Build a charger whose owner performs requests against a FakeSession."""
    zap, session = _make_zaptec(outcomes)
    return Charger({"Id": "c1"}, zap), session


def _installation_with_session(
    outcomes: list[FakeResponse | BaseException],
) -> tuple[Installation, FakeSession]:
    """Build an installation whose owner performs requests against a FakeSession."""
    zap, session = _make_zaptec(outcomes)
    return Installation({"Id": "i1"}, zap), session


@pytest.mark.asyncio
async def test_command_posts_to_send_command_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A named command resolves to its id and POSTs to SendCommand."""
    monkeypatch.setitem(ZCONST, "Commands", {"RestartCharger": 102})
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.command("restart_charger")

    method, url, _ = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/SendCommand/102")


MIXED_CONSTANTS = {
    "Observations": {"TemperatureInternal6": 202},
    "Commands": {"Unknown": 0, "ResetPlc": 802, "ClearObservationCache": 805},
    "Schema": {
        "Smart": {
            "DeviceType": 1,
            "ObservationIds": {"TemperatureInternal6": 202},
            "CommandIds": {"Unknown": 0, "ResetPlc": 802, "ClearObservationCache": 805},
        },
        "Apollo": {
            "DeviceType": 4,
            "ObservationIds": {"TemperatureEMeterPhase1": 202},
            "CommandIds": {"Unknown": 0, "SetPulseInterval": 802},
        },
    },
}
"""Constants where a Pro (Smart) and a Go (Apollo) use the same ids differently."""


@pytest.mark.asyncio
async def test_mixed_device_types_name_their_own_observations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Pro and a Go in one installation each use their own observation names."""
    monkeypatch.setattr(ZCONST, "data", MIXED_CONSTANTS)
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    state = [{"StateId": 202, "ValueAsString": "20"}]
    zap, _ = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=state) for _ in range(2)])
    inst = Installation({"Id": "i1"}, zap)
    pro = Charger({"Id": "pro", "DeviceType": 1}, zap, inst)
    go = Charger({"Id": "go", "DeviceType": 4}, zap, inst)
    inst.chargers = [pro, go]

    await pro.poll_state()
    await go.poll_state()
    assert pro["temperature_internal6"] == "20"
    assert go["temperature_e_meter_phase1"] == "20"

    inst.stream_update({"ChargerId": "pro", "StateId": 202, "ValueAsString": "21"})
    inst.stream_update({"ChargerId": "go", "StateId": 202, "ValueAsString": "22"})
    assert pro["temperature_internal6"] == "21"
    assert go["temperature_e_meter_phase1"] == "22"
    assert "temperature_e_meter_phase1" not in pro
    assert "temperature_internal6" not in go


def test_stream_log_names_observation_per_device_type(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stream log uses the observation names of the charger's device type."""
    monkeypatch.setattr(ZCONST, "data", MIXED_CONSTANTS)
    inst = Installation({"Id": "i1"}, _fake_owner())

    with caplog.at_level(logging.DEBUG, logger="pyzaptec"):
        inst._stream_log({"DeviceType": 1, "StateId": 202})  # noqa: SLF001
        inst._stream_log({"DeviceType": 4, "StateId": 202})  # noqa: SLF001

    pro_log, go_log = caplog.messages[-2:]
    assert "202 (TemperatureInternal6)" in pro_log
    assert "202 (TemperatureEMeterPhase1)" in go_log


@pytest.mark.asyncio
async def test_command_of_other_device_type_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Pro command isn't sent to a Go, where the id means something else."""
    monkeypatch.setattr(ZCONST, "data", MIXED_CONSTANTS)
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])

    go = Charger({"Id": "go", "DeviceType": 4}, zap)
    with pytest.raises(ValueError, match="Unknown command 'reset_plc'"):
        await go.command("reset_plc")
    with pytest.raises(ValueError, match="Unknown command 805"):
        await go.command(805)
    assert session.calls == []

    await Charger({"Id": "pro", "DeviceType": 1}, zap).command("reset_plc")
    assert session.calls[-1][1].endswith("chargers/pro/SendCommand/802")


@pytest.mark.parametrize("command", ["reset_plc", "ResetPlc", 805, "Unknown", "unknown", 0])
def test_is_command_valid_rejects_unsupported_command(
    monkeypatch: pytest.MonkeyPatch, command: str | int
) -> None:
    """A command that the charger type doesn't have is invalid, like in command()."""
    monkeypatch.setattr(ZCONST, "data", MIXED_CONSTANTS)
    go = Charger({"Id": "go", "DeviceType": 4}, _fake_owner())

    assert go.is_command_valid(command) is False
    with pytest.raises(ValueError, match=f"Unknown command {command!r}"):
        go.is_command_valid(command, raise_value_error_if_invalid=True)


@pytest.mark.parametrize("command", ["reset_plc", "ResetPlc", 802])
def test_is_command_valid_accepts_supported_command(
    monkeypatch: pytest.MonkeyPatch, command: str | int
) -> None:
    """A command of the charger's own type is valid."""
    monkeypatch.setattr(ZCONST, "data", MIXED_CONSTANTS)
    pro = Charger({"Id": "pro", "DeviceType": 1}, _fake_owner())
    assert pro.is_command_valid(command) is True


@pytest.mark.parametrize("command", ["authorize_charge", "AuthorizeCharge"])
def test_is_command_valid_accepts_authorize_charge(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    """authorize_charge is valid although it isn't in Zaptec's command list."""
    monkeypatch.setattr(ZCONST, "data", MIXED_CONSTANTS)
    go = Charger({"Id": "go", "DeviceType": 4}, _fake_owner())
    assert go.is_command_valid(command) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("command", "command_id"),
    [
        ("stop_charging_final", 506),
        ("StopChargingFinal", 506),
        (506, 506),
        ("resume_charging", 507),
        ("ResumeCharging", 507),
        (507, 507),
    ],
)
async def test_command_state_check_applies_to_all_command_forms(
    monkeypatch: pytest.MonkeyPatch, command: str | int, command_id: int
) -> None:
    """The state check applies to snake_case names, API names and numeric ids."""
    monkeypatch.setitem(ZCONST, "Commands", {"StopChargingFinal": 506, "ResumeCharging": 507})
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    charger.set_attributes({"ChargerOperationMode": "Disconnected", "FinalStopActive": "0"})
    assert charger.is_command_valid(command) is False
    with pytest.raises(ValueError, match="not allowed"):
        await charger.command(command)
    assert session.calls == []

    # Stop is allowed while charging, resume is allowed while paused
    if command_id == 506:  # noqa: PLR2004
        charger.set_attributes({"ChargerOperationMode": "Connected_Charging"})
    else:
        charger.set_attributes(
            {"ChargerOperationMode": "Connected_Finished", "FinalStopActive": "1"}
        )
    assert charger.is_command_valid(command) is True
    await charger.command(command)
    assert session.calls[-1][1].endswith(f"chargers/c1/SendCommand/{command_id}")


@pytest.mark.asyncio
async def test_command_authorize_charge_alias() -> None:
    """The authorize_charge alias POSTs to the authorizecharge endpoint."""
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.command("authorize_charge")

    method, url, _ = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/authorizecharge")


@pytest.mark.asyncio
async def test_command_unknown_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown command raises without issuing a request."""
    monkeypatch.setitem(ZCONST, "Commands", {})
    charger, session = _charger_with_session([])

    with pytest.raises(ValueError, match="Unknown command"):
        await charger.command("does_not_exist")
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_settings_valid() -> None:
    """Valid settings are POSTed to the charger update endpoint."""
    settings = {"maxChargeCurrent": 16}
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.set_settings(settings)

    method, url, kwargs = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/update")
    assert kwargs["json"] == settings


@pytest.mark.asyncio
async def test_set_settings_unknown_key_raises() -> None:
    """An unknown setting key raises without issuing a request."""
    charger, session = _charger_with_session([])
    with pytest.raises(ValueError, match="Unknown setting"):
        await charger.set_settings({"bogusKey": 1})
    assert session.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("settings", "match"),
    [
        pytest.param({"minChargeCurrent": 5}, "at least 6", id="min_below_6"),
        pytest.param({"minChargeCurrent": 21}, "cannot be higher", id="min_above_max"),
        pytest.param({"maxChargeCurrent": 9}, "cannot be higher", id="max_below_min"),
        pytest.param(
            {"minChargeCurrent": 16, "maxChargeCurrent": 12}, "cannot be higher", id="both"
        ),
    ],
)
async def test_set_settings_invalid_current_limits_raise(
    settings: dict[str, float], match: str
) -> None:
    """Invalid or conflicting current limits raise without issuing a request."""
    charger, session = _charger_with_session([])
    charger.set_attributes({"ChargerMinCurrent": 10, "ChargerMaxCurrent": 20})

    with pytest.raises(ValueError, match=match):
        await charger.set_settings(settings)
    assert session.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings",
    [
        pytest.param({"minChargeCurrent": 20}, id="min_equals_max"),
        pytest.param({"maxChargeCurrent": 10}, id="max_equals_min"),
        pytest.param({"minChargeCurrent": 25, "maxChargeCurrent": 32}, id="both_raised"),
    ],
)
async def test_set_settings_valid_current_limits(settings: dict[str, float]) -> None:
    """Limits given together are checked against each other, not the old values."""
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])
    charger.set_attributes({"ChargerMinCurrent": 10, "ChargerMaxCurrent": 20})

    await charger.set_settings(settings)

    assert session.calls[-1][2]["json"] == settings


@pytest.mark.asyncio
async def test_set_settings_checks_against_previous_change() -> None:
    """A change is checked against the previous one, also before the next poll."""
    charger, session = _charger_with_session(
        [FakeResponse(HTTPStatus.OK, json_data={}), FakeResponse(HTTPStatus.OK, json_data={})]
    )
    charger.set_attributes({"ChargerMinCurrent": 16, "ChargerMaxCurrent": 32})

    await charger.set_settings({"minChargeCurrent": 6})
    await charger.set_settings({"maxChargeCurrent": 10})
    calls = len(session.calls)

    with pytest.raises(ValueError, match="cannot be higher"):
        await charger.set_settings({"minChargeCurrent": 16})
    assert len(session.calls) == calls


@pytest.mark.asyncio
async def test_set_settings_failed_request_keeps_old_limits() -> None:
    """The limits are not changed when Zaptec rejects the request."""
    charger, _ = _charger_with_session([FakeResponse(HTTPStatus.BAD_REQUEST)])
    charger.set_attributes({"ChargerMinCurrent": 16, "ChargerMaxCurrent": 32})

    with pytest.raises(RequestError):
        await charger.set_settings({"minChargeCurrent": 6})
    assert charger["charger_min_current"] == 16  # noqa: PLR2004


@pytest.mark.asyncio
async def test_authorize_charge_posts() -> None:
    """authorize_charge POSTs to the authorizecharge endpoint."""
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.authorize_charge()

    method, url, _ = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/authorizecharge")


def _archived_page(*ids: str, cursor: str | None = None, has_more: bool = False) -> FakeResponse:
    """Return a page of archived sessions."""
    sessions = [
        {"id": i, "chargerId": "c1", "startDateTime": "2026-01-01T00:00:00Z"} for i in ids
    ]
    return FakeResponse(
        HTTPStatus.OK,
        json_data={"sessions": sessions, "cursor": cursor, "hasMore": has_more},
    )


@pytest.mark.asyncio
async def test_get_archived_sessions_follows_cursor() -> None:
    """All pages are fetched with the same filters, passing on the cursor."""
    charger, session = _charger_with_session(
        [
            _archived_page("s1", "s2", cursor="abc", has_more=True),
            _archived_page("s3", cursor="def"),
        ]
    )

    result = [
        s["id"]
        async for s in charger.get_archived_sessions(
            from_time=datetime(2026, 1, 1, tzinfo=UTC),
            to_time=datetime(2026, 1, 2, tzinfo=UTC),
        )
    ]

    assert result == ["s1", "s2", "s3"]
    params = {
        "ChargerId": "c1",
        "PageSize": 200,
        "From": "2026-01-01T00:00:00+00:00",
        "To": "2026-01-02T00:00:00+00:00",
    }
    method, url, _ = session.calls[0]
    assert method == "get"
    assert url == "https://api.zaptec.com/api/sessions/archived"
    assert [call[2]["params"] for call in session.calls] == [params, {**params, "Cursor": "abc"}]


@pytest.mark.asyncio
async def test_get_archived_sessions_stops_fetching_when_caller_stops() -> None:
    """The next page isn't requested if the caller stops within the first one."""
    charger, session = _charger_with_session(
        [_archived_page("s1", "s2", cursor="abc", has_more=True)]
    )

    async for _ in charger.get_archived_sessions():
        break

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_get_archived_sessions_default_period() -> None:
    """Without dates, the last 30 days are fetched."""
    charger, session = _charger_with_session([_archived_page()])

    before = datetime.now(UTC)
    assert [s async for s in charger.get_archived_sessions()] == []
    after = datetime.now(UTC)

    _method, _url, kwargs = session.calls[0]
    from_time = datetime.fromisoformat(kwargs["params"]["From"])
    to_time = datetime.fromisoformat(kwargs["params"]["To"])
    assert before <= to_time <= after
    assert to_time - from_time == timedelta(days=30)


@pytest.mark.asyncio
async def test_get_archived_sessions_from_time_follows_to_time() -> None:
    """With only to_time given, the 30 days before it are fetched."""
    charger, session = _charger_with_session([_archived_page()])

    to_time = datetime(2026, 3, 31, tzinfo=UTC)
    assert [s async for s in charger.get_archived_sessions(to_time=to_time)] == []

    _method, _url, kwargs = session.calls[0]
    assert kwargs["params"]["From"] == "2026-03-01T00:00:00+00:00"
    assert kwargs["params"]["To"] == "2026-03-31T00:00:00+00:00"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [1, 4], ids=["user", "maintainer"])
async def test_get_archived_sessions_blocked_without_owner_role(
    user_roles: None, role: int
) -> None:
    """A known role without Owner raises InsufficientRoleError without calling the API."""
    zap, session = _make_zaptec([])
    charger = Charger({"Id": "c1", "CurrentUserRoles": role}, zap)

    with pytest.raises(InsufficientRoleError, match="requires the Owner role"):
        await anext(charger.get_archived_sessions())
    assert session.calls == []


@pytest.mark.asyncio
async def test_get_archived_sessions_allowed_for_owner_role(user_roles: None) -> None:
    """An Owner role lets the call through to the API."""
    zap, _ = _make_zaptec([_archived_page("s1")])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 2}, zap)

    assert [s["id"] async for s in charger.get_archived_sessions()] == ["s1"]


@pytest.mark.asyncio
async def test_get_archived_sessions_unknown_role_raises_403() -> None:
    """If the role isn't known yet, Zaptec's own 403 is raised to the caller."""
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.FORBIDDEN)])

    with pytest.raises(RequestError) as exc_info:
        await anext(charger.get_archived_sessions())

    assert exc_info.value.error_code == HTTPStatus.FORBIDDEN
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_permanent_cable_lock_payload() -> None:
    """The permanent cable lock is sent under Cable.PermanentLock."""
    expected = {"Cable": {"PermanentLock": True}}
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.set_permanent_cable_lock(lock=True)

    method, url, kwargs = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/localSettings")
    assert kwargs["json"] == expected


@pytest.mark.asyncio
async def test_set_hmi_brightness_payload() -> None:
    """The HMI brightness is sent under Device.HmiBrightness."""
    brightness = 0.5
    expected = {"Device": {"HmiBrightness": brightness}}
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.set_hmi_brightness(brightness)

    method, url, kwargs = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/localSettings")
    assert kwargs["json"] == expected


# ---------------------------------------------------------------------------
#   Installation current-limit setters
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_set_limit_current_available_current() -> None:
    """A single availableCurrent limit is POSTed to the installation update."""
    expected = {"availableCurrent": 16}
    inst, session = _installation_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await inst.set_limit_current(**expected)

    method, url, kwargs = session.calls[-1]
    assert method == "post"
    assert url.endswith("installation/i1/update")
    assert kwargs["json"] == expected


@pytest.mark.asyncio
async def test_set_limit_current_requires_current_argument() -> None:
    """Calling without any current argument raises."""
    inst, session = _installation_with_session([])
    with pytest.raises(ValueError, match="availableCurrent"):
        await inst.set_limit_current()
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_limit_current_partial_phases_raise() -> None:
    """Providing availableCurrent with only some per-phase currents raises."""
    inst, session = _installation_with_session([])
    with pytest.raises(ValueError, match="all of them must be set"):
        await inst.set_limit_current(availableCurrent=10, availableCurrentPhase1=10)
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_limit_current_out_of_range_raises() -> None:
    """A current above the installation maximum raises."""
    inst, session = _installation_with_session([])
    with pytest.raises(ValueError, match="between 0 and"):
        await inst.set_limit_current(availableCurrent=1000)
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_three_to_one_phase_switch_current() -> None:
    """The 3-to-1 phase switch current is POSTed to the installation update."""
    current = 16
    expected = {"threeToOnePhaseSwitchCurrent": current}
    inst, session = _installation_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await inst.set_three_to_one_phase_switch_current(current)

    method, url, kwargs = session.calls[-1]
    assert method == "post"
    assert url.endswith("installation/i1/update")
    assert kwargs["json"] == expected


@pytest.mark.asyncio
async def test_set_three_to_one_phase_switch_current_out_of_range_raises() -> None:
    """An out-of-range 3-to-1 phase switch current raises."""
    inst, session = _installation_with_session([])
    with pytest.raises(ValueError, match="between 0 and"):
        await inst.set_three_to_one_phase_switch_current(1000)
    assert session.calls == []


# ---------------------------------------------------------------------------
#   Charger.poll_info / poll_state
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_poll_info_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """poll_info fetches the charger and applies the attributes."""
    # Payload validation has its own tests; bypass it here.
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    charger, _ = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={"Id": "c1"})])
    charger.set_attributes = Mock()

    await charger.poll_info()

    charger.set_attributes.assert_called_once()


@pytest.mark.asyncio
async def test_poll_info_falls_back_to_charger_list_on_forbidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 403 on the charger endpoint falls back to the chargers list."""
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    charger, _ = _charger_with_session(
        [
            FakeResponse(HTTPStatus.FORBIDDEN),
            FakeResponse(HTTPStatus.OK, json_data={"Data": [{"Id": "c1", "Name": "x"}]}),
        ]
    )
    charger.set_attributes = Mock()

    await charger.poll_info()

    # Reached only via the fallback branch, since the first request raised.
    charger.set_attributes.assert_called_once()


@pytest.mark.asyncio
async def test_poll_info_non_forbidden_error_propagates() -> None:
    """A non-403 error is re-raised rather than falling back."""
    charger, _ = _charger_with_session([FakeResponse(HTTPStatus.NOT_FOUND)])
    with pytest.raises(RequestError):
        await charger.poll_info()


@pytest.mark.asyncio
async def test_poll_state_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """poll_state fetches the state list and applies the mapped attributes."""
    monkeypatch.setitem(ZCONST, "Observations", {"current": 1})
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    charger, session = _charger_with_session(
        [FakeResponse(HTTPStatus.OK, json_data=[{"StateId": 1, "ValueAsString": "5"}])]
    )
    charger.set_attributes = Mock()

    await charger.poll_state()

    _, url, _ = session.calls[-1]
    assert url.endswith("chargers/c1/state")
    charger.set_attributes.assert_called_once_with({"current": "5"})


@pytest.mark.asyncio
async def test_poll_state_clears_session_attribute_when_value_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A session that ends clears the attribute instead of leaving it stale."""
    monkeypatch.setitem(ZCONST, "Observations", {"ChargerCurrentUserUuid": 722})
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    charger, _ = _charger_with_session(
        [
            FakeResponse(
                HTTPStatus.OK,
                json_data=[{"StateId": 722, "ValueAsString": "nfc-abc123"}],
            ),
            FakeResponse(HTTPStatus.OK, json_data=[{"StateId": 722}]),
        ]
    )

    await charger.poll_state()
    assert charger.get("charger_current_user_uuid") == "nfc-abc123"

    await charger.poll_state()
    assert charger.get("charger_current_user_uuid") == ""


@pytest.mark.asyncio
async def test_poll_state_forbidden_is_ignored() -> None:
    """A 403 on the state endpoint is swallowed (no attribute update)."""
    charger, _ = _charger_with_session([FakeResponse(HTTPStatus.FORBIDDEN)])
    charger.set_attributes = Mock()

    await charger.poll_state()

    charger.set_attributes.assert_not_called()


# ---------------------------------------------------------------------------
#   Installation.poll_firmware_info
# ---------------------------------------------------------------------------


def _firmware_setup(*responses: dict) -> Charger:
    """Build a registered installation and charger with canned firmware responses."""
    inst_id = "abcdef01-2345-6789-abcd-ef0123456789"
    zap, _ = _make_zaptec(
        [
            FakeResponse(HTTPStatus.OK, json_data=[{"ChargerId": "c1", **response}])
            for response in responses
        ]
    )
    inst = Installation({"Id": inst_id}, zap)
    charger = Charger({"Id": "c1"}, zap)
    zap.register(inst_id, inst)
    zap.register("c1", charger)
    return charger


FULL_FIRMWARE = {"CurrentVersion": "6.0.6", "AvailableVersion": "6.0.7", "IsUpToDate": False}


@pytest.mark.asyncio
async def test_poll_firmware_info_keeps_current_version_when_others_missing() -> None:
    """A charger reporting only its current version keeps that version (custom-components/zaptec#448)."""
    charger = _firmware_setup({"CurrentVersion": "6.0.7", "DeviceType": 4})

    await charger.zaptec["abcdef01-2345-6789-abcd-ef0123456789"].poll_firmware_info()

    assert charger.get("firmware_current_version") == "6.0.7"
    assert charger.get("firmware_available_version") is None
    assert charger.get("firmware_update_to_date") is None


@pytest.mark.asyncio
async def test_poll_firmware_info_clears_available_version_when_it_disappears() -> None:
    """A version the API stops reporting doesn't stay stale."""
    charger = _firmware_setup(FULL_FIRMWARE, {"CurrentVersion": "6.0.7"})
    inst = charger.zaptec["abcdef01-2345-6789-abcd-ef0123456789"]

    await inst.poll_firmware_info()
    assert charger.get("firmware_available_version") == "6.0.7"

    await inst.poll_firmware_info()
    assert charger.get("firmware_current_version") == "6.0.7"
    assert charger.get("firmware_available_version") is None


@pytest.mark.asyncio
async def test_poll_firmware_info_keeps_available_version_when_current_missing() -> None:
    """A charger without a current version keeps its available version (custom-components/zaptec#400)."""
    charger = _firmware_setup({"AvailableVersion": "6.0.7"})

    await charger.zaptec["abcdef01-2345-6789-abcd-ef0123456789"].poll_firmware_info()

    assert charger.get("firmware_current_version") is None
    assert charger.get("firmware_available_version") == "6.0.7"


@pytest.mark.asyncio
async def test_poll_firmware_info_clears_all_versions_when_all_disappear() -> None:
    """A charger that stops reporting firmware fields doesn't keep stale versions."""
    charger = _firmware_setup(FULL_FIRMWARE, {})
    inst = charger.zaptec["abcdef01-2345-6789-abcd-ef0123456789"]

    await inst.poll_firmware_info()
    assert charger.get("firmware_current_version") == "6.0.6"

    await inst.poll_firmware_info()
    assert charger.get("firmware_current_version") is None
    assert charger.get("firmware_available_version") is None
    assert charger.get("firmware_update_to_date") is None


@pytest.mark.asyncio
async def test_poll_firmware_info_warns_once_about_missing_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The missing fields are named in a warning that isn't repeated on every poll."""
    charger = _firmware_setup(FULL_FIRMWARE, *[{"CurrentVersion": "6.0.7"}] * 2)
    inst = charger.zaptec["abcdef01-2345-6789-abcd-ef0123456789"]

    await inst.poll_firmware_info()
    assert "Missing firmware info" not in caplog.text

    await inst.poll_firmware_info()
    await inst.poll_firmware_info()
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert warnings == [
        f"Missing firmware info for charger {charger.qual_id}: AvailableVersion, IsUpToDate"
    ]


# ---------------------------------------------------------------------------
#   Zaptec._refresh_token / login
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_stores_and_uses_access_token() -> None:
    """A successful login obtains a token and sends it on later requests."""
    zap, session = _make_zaptec(
        [
            FakeResponse(HTTPStatus.OK, json_data={"access_token": "abc"}),
            FakeResponse(HTTPStatus.OK, json_data={}),
        ]
    )

    await zap.login()
    await zap.request("some/url")

    _, _, kwargs = session.calls[-1]
    assert kwargs["headers"]["Authorization"] == "Bearer abc"


@pytest.mark.asyncio
async def test_login_bad_credentials_raises_authentication_error() -> None:
    """A 400 from the token endpoint raises AuthenticationError."""
    zap, _ = _make_zaptec(
        [FakeResponse(HTTPStatus.BAD_REQUEST, json_data={"error_description": "nope"})]
    )
    with pytest.raises(AuthenticationError):
        await zap.login()


# ---------------------------------------------------------------------------
#   Assorted small accessors / lifecycle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_command_by_numeric_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """A numeric command id is sent directly to SendCommand."""
    monkeypatch.setitem(ZCONST, "Commands", {"RestartCharger": 102})
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.command(102)

    _, url, _ = session.calls[-1]
    assert url.endswith("chargers/c1/SendCommand/102")


@pytest.mark.asyncio
async def test_installation_poll_info_strips_logo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """poll_info removes the bulky SupportGroup logo before storing attributes."""
    monkeypatch.setattr("pyzaptec.api.validate", Mock())
    inst, _ = _installation_with_session(
        [FakeResponse(HTTPStatus.OK, json_data={"SupportGroup": {"LogoBase64": "AAAA"}})]
    )
    inst.set_attributes = Mock()

    await inst.poll_info()

    inst.set_attributes.assert_called_once()
    stored = inst.set_attributes.call_args[0][0]
    assert stored["SupportGroup"]["LogoBase64"].startswith("<Removed")


def test_charger_is_charging() -> None:
    """is_charging reflects the operation mode."""
    assert Charger({"ChargerOperationMode": "Connected_Charging"}, _fake_owner()).is_charging()
    assert not Charger({"ChargerOperationMode": "Disconnected"}, _fake_owner()).is_charging()


def test_charger_model_from_device_id() -> None:
    """The model is derived from the DeviceId prefix."""
    chg = Charger({"DeviceId": "ZAP123456"}, _fake_owner())
    assert chg.model_prefix == "ZAP"
    assert chg.model == "Zaptec Go"


def test_zaptec_collections_and_accessors() -> None:
    """objects/installations/chargers and iteration reflect the registry."""
    zap, _ = _make_zaptec([])
    inst = Installation({"Id": "i1"}, zap)
    chg = Charger({"Id": "c1"}, zap)
    zap.register("i1", inst)
    zap.register("c1", chg)

    ids = {"i1", "c1"}
    assert set(zap) == ids  # __iter__
    assert len(zap) == len(ids)  # __len__
    # ZaptecBase subclasses Mapping (unhashable), so compare as lists.
    objs = list(zap.objects())
    assert inst in objs
    assert chg in objs
    assert list(zap.installations) == [inst]
    assert list(zap.chargers) == [chg]

    zap.unregister("c1")
    assert set(zap) == {"i1"}


@pytest.mark.asyncio
async def test_build_hierarchy_handles_null_circuit_chargers() -> None:
    """A null Circuit.Chargers (nullable per the API docs) yields no chargers, not a TypeError."""

    hierarchy_payload = {
        "Id": "abcdef01-2345-6789-abcd-ef0123456789",
        "Circuits": [
            {
                "Id": "11111111-1111-1111-1111-111111111111",
                "MaxCurrent": 32.0,
                "Chargers": None,
            },
        ],
    }
    zap, _ = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data=hierarchy_payload)])
    inst = Installation({"Id": "abcdef01-2345-6789-abcd-ef0123456789"}, zap)
    zap.register(inst.id, inst)

    await inst.build()

    assert inst.chargers == []


@pytest.mark.asyncio
async def test_build_hierarchy_charger_with_device_type_survives_full_build() -> None:
    """A hierarchy-only charger gets a DeviceType from Zaptec.build().

    A charger seen only via the hierarchy is never re-merged with the /chargers
    list, so its DeviceType comes solely from the hierarchy stub -- which the
    Charger model now requires. Drives the full build() to prove no KeyError.
    """
    inst_id = "abcdef01-2345-6789-abcd-ef0123456789"
    charger_id = "12345678-90ab-cdef-1234567890ab"

    outcomes = [
        FakeResponse(HTTPStatus.OK, json_data={}),  # constants
        FakeResponse(  # installation list
            HTTPStatus.OK, json_data={"Pages": 1, "Data": [{"Id": inst_id}]}
        ),
        FakeResponse(  # installation/{id}/hierarchy
            HTTPStatus.OK,
            json_data={
                "Id": inst_id,
                "Circuits": [
                    {
                        "Id": "11111111-1111-1111-1111-111111111111",
                        "MaxCurrent": 32.0,
                        "Chargers": [{"Id": charger_id, "DeviceType": 4}],
                    },
                ],
            },
        ),
        FakeResponse(  # chargers list
            HTTPStatus.OK,
            json_data={"Pages": 1, "Data": [{"Id": charger_id, "DeviceType": 4}]},
        ),
    ]
    zap, _ = _make_zaptec(outcomes)

    await zap.build()

    assert zap.is_built
    charger: Charger = zap[charger_id]
    # str(val) fallback: the constants schema has no DeviceType entry here. The
    # point is only that build() populated it at all.
    assert charger["DeviceType"] == "4"


@pytest.mark.asyncio
async def test_zaptec_async_context_manager_closes_internal_client() -> None:
    """Entering/exiting the context manager works with an internally-created client."""
    async with Zaptec("user", "pass") as zap:
        assert isinstance(zap, Zaptec)


# ---------------------------------------------------------------------------
#   Installation write-call role gating
# ---------------------------------------------------------------------------


@pytest.fixture
def user_roles(monkeypatch: pytest.MonkeyPatch) -> None:
    """Populate ZCONST.UserRoles so CurrentUserRoles ints convert to role names."""
    monkeypatch.setitem(ZCONST, "UserRoles", {"User": 1, "Owner": 2, "Maintainer": 4})


@pytest.mark.asyncio
async def test_set_limit_current_blocked_for_user_only_role(user_roles: None) -> None:
    """A User-only role raises InsufficientRoleError without calling the API."""
    zap, session = _make_zaptec([])
    inst = Installation({"Id": "i1", "CurrentUserRoles": 1}, zap)

    with pytest.raises(InsufficientRoleError, match="Owner or Service"):
        await inst.set_limit_current(availableCurrent=10)
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_limit_current_allowed_for_owner_role(user_roles: None) -> None:
    """An Owner role lets the call through to the API."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    inst = Installation({"Id": "i1", "CurrentUserRoles": 2}, zap)

    await inst.set_limit_current(availableCurrent=10)

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_limit_current_allowed_for_maintainer_role(user_roles: None) -> None:
    """A Maintainer (Service) role lets the call through to the API."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    inst = Installation({"Id": "i1", "CurrentUserRoles": 4}, zap)

    await inst.set_limit_current(availableCurrent=10)

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_limit_current_allowed_when_role_unknown() -> None:
    """No CurrentUserRoles observed yet -> fall through, let the API decide."""
    inst, session = _installation_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await inst.set_limit_current(availableCurrent=10)

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_three_to_one_phase_switch_current_blocked_for_user_only_role(
    user_roles: None,
) -> None:
    """A User-only role raises InsufficientRoleError without calling the API."""
    zap, session = _make_zaptec([])
    inst = Installation({"Id": "i1", "CurrentUserRoles": 1}, zap)

    with pytest.raises(InsufficientRoleError, match="Owner or Service"):
        await inst.set_three_to_one_phase_switch_current(10)
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_three_to_one_phase_switch_current_allowed_for_owner_role(
    user_roles: None,
) -> None:
    """An Owner role lets the call through to the API."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    inst = Installation({"Id": "i1", "CurrentUserRoles": 2}, zap)

    await inst.set_three_to_one_phase_switch_current(10)

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_settings_blocked_for_user_only_role(user_roles: None) -> None:
    """A User-only role raises InsufficientRoleError without calling the API."""
    zap, session = _make_zaptec([])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 1}, zap)

    with pytest.raises(InsufficientRoleError, match="Owner or Service"):
        await charger.set_settings({"maxChargeCurrent": 16})
    assert session.calls == []


@pytest.mark.asyncio
async def test_set_settings_allowed_for_owner_role(user_roles: None) -> None:
    """An Owner role lets the call through to the API."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 2}, zap)

    await charger.set_settings({"maxChargeCurrent": 16})

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_settings_allowed_when_role_unknown() -> None:
    """No CurrentUserRoles observed yet -> fall through, let the API decide."""
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.set_settings({"maxChargeCurrent": 16})

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_command_blocked_for_user_only_role(
    user_roles: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A User-only role raises InsufficientRoleError without calling the API."""
    monkeypatch.setitem(ZCONST, "Commands", {"RestartCharger": 102})
    zap, session = _make_zaptec([])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 1}, zap)

    with pytest.raises(InsufficientRoleError, match="Owner or Service"):
        await charger.command("restart_charger")
    assert session.calls == []


@pytest.mark.asyncio
async def test_command_allowed_for_maintainer_role(
    user_roles: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Maintainer (Service) role lets the call through to the API."""
    monkeypatch.setitem(ZCONST, "Commands", {"RestartCharger": 102})
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 4}, zap)

    await charger.command("restart_charger")

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_command_allowed_when_role_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    """No CurrentUserRoles observed yet -> fall through, let the API decide."""
    monkeypatch.setitem(ZCONST, "Commands", {"RestartCharger": 102})
    charger, session = _charger_with_session([FakeResponse(HTTPStatus.OK, json_data={})])

    await charger.command("restart_charger")

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_command_authorize_charge_alias_not_gated(user_roles: None) -> None:
    """The undocumented authorize_charge alias is never role-gated, even for User-only."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 1}, zap)

    await charger.command("authorize_charge")

    method, url, _ = session.calls[-1]
    assert method == "post"
    assert url.endswith("chargers/c1/authorizecharge")


@pytest.mark.asyncio
async def test_authorize_charge_not_gated_for_user_only_role(user_roles: None) -> None:
    """authorize_charge is undocumented and deliberately not role-gated."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 1}, zap)

    await charger.authorize_charge()

    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_set_hmi_brightness_not_gated_for_user_only_role(user_roles: None) -> None:
    """set_hmi_brightness (localSettings) is undocumented and deliberately not role-gated."""
    zap, session = _make_zaptec([FakeResponse(HTTPStatus.OK, json_data={})])
    charger = Charger({"Id": "c1", "CurrentUserRoles": 1}, zap)

    await charger.set_hmi_brightness(0.5)

    assert len(session.calls) == 1
