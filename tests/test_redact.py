"""Tests for redact.py in the Zaptec custom component."""

from __future__ import annotations

import pytest

from pyzaptec.redact import Redactor
from pyzaptec.zconst import ZCONST


def test_call_no_redact_returns_original() -> None:
    """Test that __call__ returns the original object when do_redact=False."""
    no_redactor = Redactor(do_redact=False)
    no_redactor.add("secret_value", key="KeyName", ctx="context")
    data = {"KeyName": "secret_value"}
    assert no_redactor(data) == data

    redactor = Redactor(do_redact=True)
    redactor.add("secret_value", key="KeyName", ctx="context")
    data = {"KeyName": "secret_value"}
    assert redactor(data) != data


@pytest.fixture
def redactor(zaptec_constants: dict) -> Redactor:
    """Make sure zconst is properly initialized and return initialize redactor."""
    ZCONST.clear()
    ZCONST.update(zaptec_constants)
    return Redactor(do_redact=True)


def test_add_and_dumps_creates_entries(redactor: Redactor) -> None:
    """Test that add() and dumps() correctly register and output redactions."""
    replacement = redactor.add("secret_value", key="KeyName", ctx="context")

    assert "Redact" in replacement
    assert "secret_value" in redactor.redacts
    assert replacement in redactor.redact_info

    dump_output = redactor.dumps()
    assert "secret_value" in dump_output


def test_add_uid_uses_uid_tail(redactor: Redactor) -> None:
    """Test that add_uid() produces correct placeholder with UID suffix."""
    uid = "1234567890abcdef"

    replacement = redactor.add_uid(uid, "User", ctx="ctx")
    assert replacement.startswith("<--User[")
    assert uid[-6:] in replacement
    assert replacement in redactor.redact_info


def test_call_handles_lists_and_tuples(redactor: Redactor) -> None:
    """Test that lists, tuples, and sets are iterated and redacted."""
    result = redactor(["a", "b"], key="Address", ctx="ctx")
    assert isinstance(result, list)

    result_tuple = redactor(("a", "b"), key="City", ctx="ctx")
    assert isinstance(result_tuple, list)

    result_set = redactor({"a", "b"}, key="City", ctx="ctx")
    assert isinstance(result_set, list)


def test_call_handles_dict_and_second_pass(redactor: Redactor) -> None:
    """Test that dictionaries are processed and redacted correctly."""
    needs_redaction = "123 main"
    obj = {"Address": needs_redaction, "Other": "notredacted"}
    result = redactor(obj)
    assert any("Redact" in str(v) for v in result.values())
    assert not any(needs_redaction in str(v) for v in result.values())

    nested = {"Address": {"City": "A"}}
    result_2 = redactor(nested, second_pass=True)
    assert isinstance(result_2, dict)


def test_call_existing_redacted_reused(redactor: Redactor) -> None:
    """Test that previously redacted values are reused."""
    replacement = redactor.add("foo", ctx="ctx")
    assert redactor("foo") == replacement


def test_call_never_redact_values(redactor: Redactor) -> None:
    """Test that values in NEVER_REDACT are not redacted."""
    for val in redactor.NEVER_REDACT:
        out = redactor(val, key="Address")
        assert out == val


def test_call_string_containing_redacted_replacement(redactor: Redactor) -> None:
    """Test that strings containing previously redacted substrings are replaced."""
    replacement = redactor.add("secret", ctx="ctx")
    text = "prefix secret suffix"

    result = redactor(text)
    assert replacement in result
    assert "secret" not in result


def test_call_no_redact_case(redactor: Redactor) -> None:
    """Test that non-sensitive keys are not redacted."""
    val = "notredacted"
    result = redactor(val, key="NonSensitive")
    assert result == val


def test_redact_statelist_redacts_when_keyv_in_redact_keys(redactor: Redactor) -> None:
    """Test that redact_statelist() redacts correctly when observation matches."""
    # 950=MacMain is one of the states that needs redaction
    objs = [{"StateId": 950, "Value": "abc"}]
    out = redactor.redact_statelist(objs, ctx="ctx")

    assert out[0]["StateId"] == "950 (MacMain)"
    assert "<--" in out[0]["Value"]
    assert "abc" not in out[0]["Value"]

    # 702=ChargeMode is not one of the states that needs redaction
    objs_2 = [{"StateId": 702, "Value": "should_stay"}]
    out_2 = redactor.redact_statelist(objs_2)
    assert out_2[0]["StateId"] == "702 (ChargeMode)"
    assert out_2[0]["Value"] == "should_stay"

    objs_3 = [{"OtherKey": 5, "Value": "whatever"}]
    assert redactor.redact_statelist(objs_3) == objs_3

    unknown_stateid = 5
    obj_4 = [{"StateId": unknown_stateid, "Value": "unknown_stateid_should_stay"}]
    out_4 = redactor.redact_statelist(obj_4)
    assert out_4[0]["StateId"] == unknown_stateid
    assert out_4[0]["Value"] == "unknown_stateid_should_stay"


def test_redact_statelist_handles_value_as_string(redactor: Redactor) -> None:
    """Test that redact_statelist() handles ValueAsString fields correctly."""
    # 950=MacMain is one of the states that needs redaction
    objs = [{"StateId": 950, "ValueAsString": "abc"}]
    out = redactor.redact_statelist(objs, ctx="ctx")

    assert out[0]["StateId"] == "950 (MacMain)"
    assert "<--" in out[0]["ValueAsString"]
    assert "abc" not in out[0]["ValueAsString"]

    # 702=ChargeMode is not one of the states that needs redaction
    objs_2 = [{"StateId": 702, "ValueAsString": "should_stay"}]
    out_2 = redactor.redact_statelist(objs_2)
    assert out_2[0]["StateId"] == "702 (ChargeMode)"
    assert out_2[0]["ValueAsString"] == "should_stay"

    objs_3 = [{"OtherKey": 5, "ValueAsString": "whatever"}]
    assert redactor.redact_statelist(objs_3) == objs_3

    unknown_stateid = 5
    obj_4 = [{"StateId": unknown_stateid, "ValueAsString": "unknown_stateid_should_stay"}]
    out_4 = redactor.redact_statelist(obj_4)
    assert out_4[0]["StateId"] == unknown_stateid
    assert out_4[0]["ValueAsString"] == "unknown_stateid_should_stay"


def test_redact_statelist_handles_unknown_key_with_value_in_need_of_redaction(
    redactor: Redactor,
) -> None:
    """Test that redact_statelist() handles redactable content in a state with unknown stateid."""
    # 950=MacMain is one of the states that needs redaction
    objs = [{"StateId": 950, "ValueAsString": "this_should_be_redacted"}]
    out = redactor.redact_statelist(objs, ctx="ctx")
    assert out[0]["StateId"] == "950 (MacMain)"
    assert "<--" in out[0]["ValueAsString"]
    assert "this_should_be_redacted" not in out[0]["ValueAsString"]

    unknown_stateid = 5
    obj_2 = [
        {
            "StateId": unknown_stateid,
            "ValueAsString": "String containing this_should_be_redacted",
        }
    ]
    out_2 = redactor.redact_statelist(obj_2)

    assert out_2[0]["StateId"] == unknown_stateid
    assert "String containing <--" in out_2[0]["ValueAsString"]
    assert "this_should_be_redacted" not in out_2[0]["ValueAsString"]


def test_redact_statelist_uses_device_type(redactor: Redactor) -> None:
    """Test that redact_statelist() names device specific observations."""
    objs = [{"StateId": 202, "Value": "20"}, {"StateId": 950, "Value": "abc"}]
    out = redactor.redact_statelist(objs, device_type="Apollo")
    assert out[0]["StateId"] == "202 (TemperatureEMeterPhase1)"
    # MacMain is missing from the Apollo schema, but must still be redacted
    assert out[1]["StateId"] == "950 (MacMain)"
    assert "abc" not in out[1]["Value"]


@pytest.mark.parametrize("state_id", [863, 1140])
def test_redact_statelist_redacts_device_specific_secrets(
    redactor: Redactor, state_id: int
) -> None:
    """Secrets are redacted even if the device type's constants aren't loaded."""
    ZCONST.clear()
    out = redactor.redact_statelist([{"StateId": state_id, "ValueAsString": "my_secret"}])
    assert "<--" in out[0]["ValueAsString"]
    assert "my_secret" not in str(out)


@pytest.mark.parametrize(
    "key",
    [
        "ContactEmail",
        "OcppInitialChargePointPassword",
        "PropertyOcppDefaultIdTag",
        "PropertyOcppPassword",
        "WebhooksAuthPayload",
        # Attribute names, as returned by asdict()
        "ocpp_native_authorization_key",
        "pin",
        "property_ocpp_password",
        # Names of observations that are missing from the constants
        "StateId 863",
        "state_id 1140",
    ],
)
def test_secret_fields_are_redacted(redactor: Redactor, key: str) -> None:
    """Secrets are redacted by API name and by attribute name."""
    out = redactor({"Active": "my_value", key: "my_secret"})
    assert out["Active"] == "my_value"
    assert "my_secret" not in str(out)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("51234.5", "51234.5"),
        ("0.1234", "0.1234"),
        ("1234.5", "1234.5"),
        ("12:34:56.123456Z", "12:34:56.123456Z"),
        ("a1234b", "a1234b"),
        ("PIN: 1234.", "PIN: <PIN>."),
        ('{"PinCode":"1234"}', '{"PinCode":"<PIN>"}'),
        ("/api/1234/x", "/api/<PIN>/x"),
    ],
)
def test_short_number_is_only_redacted_on_its_own(
    redactor: Redactor, text: str, expected: str
) -> None:
    """A PIN is not replaced inside a longer number or word."""
    redactor.add("1234", replace_by="<PIN>")
    assert redactor(text) == expected


def test_long_secret_is_redacted_inside_text(redactor: Redactor) -> None:
    """Longer secrets are replaced everywhere, also when they are digits only."""
    redactor.add("12345678", replace_by="<ID>")
    assert redactor("x12345678y") == "x<ID>y"
