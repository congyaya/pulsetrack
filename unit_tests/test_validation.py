"""Per-event validation and password policy."""
import pytest

from pulsetrack.security import passwords
from pulsetrack.validation.schemas import EventValidationError, validate_event


def _valid_event(**over):
    base = {
        "event_name": "signup",
        "ts": 1_700_000_000_000,
        "session_id": "s1",
        "user_id": "u1",
    }
    base.update(over)
    return base


def test_valid_event_normalizes():
    ev = validate_event(_valid_event(platform="iOS"))
    assert ev["event_name"] == "signup"
    assert ev["platform"] == "iOS"
    assert ev["properties"] == {}


def test_non_dict_rejected():
    with pytest.raises(EventValidationError):
        validate_event(["not", "a", "dict"])


@pytest.mark.parametrize("field", ["event_name", "ts", "session_id", "user_id"])
def test_missing_required_field_rejected(field):
    ev = _valid_event()
    del ev[field]
    with pytest.raises(EventValidationError):
        validate_event(ev)


def test_ts_must_be_int_not_bool():
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(ts=True))
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(ts="123"))


def test_event_name_too_long_rejected():
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(event_name="x" * 129))


def test_too_many_properties_rejected():
    props = {f"k{i}": i for i in range(51)}
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(properties=props))


def test_exactly_50_properties_ok():
    props = {f"k{i}": i for i in range(50)}
    ev = validate_event(_valid_event(properties=props))
    assert len(ev["properties"]) == 50


def test_non_string_property_key_rejected():
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(properties={1: "x"}))


def test_scalar_property_values_ok():
    ev = validate_event(_valid_event(
        properties={"s": "text", "i": 3, "f": 1.5, "b": True, "n": None}
    ))
    assert ev["properties"]["b"] is True
    assert ev["properties"]["n"] is None


@pytest.mark.parametrize("bad_value", [
    {"nested": 1},   # dict is not a JSON scalar
    ["a", "b"],      # list is not a JSON scalar
])
def test_non_scalar_property_value_rejected(bad_value):
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(properties={"k": bad_value}))


def test_oversized_property_value_rejected():
    with pytest.raises(EventValidationError):
        validate_event(_valid_event(properties={"k": "x" * 2000}))


def test_password_policy_min_length():
    with pytest.raises(ValueError):
        passwords.validate_policy("short7!")  # 7 chars
    passwords.validate_policy("longenough")  # 10 chars, no raise


def test_password_hash_and_verify():
    h = passwords.hash_password("correct-horse")
    assert h != "correct-horse"
    assert passwords.verify_password("correct-horse", h) is True
    assert passwords.verify_password("wrong", h) is False


def test_password_too_short_cannot_hash():
    with pytest.raises(ValueError):
        passwords.hash_password("1234567")
