"""Funnel conversion: monotonic ordering, drop-off, edge cases."""
import pytest

from pulsetrack.errors import ApiError
from pulsetrack.services import funnel

DAY = 86_400_000
NOW = 100 * DAY
BASE = 99 * DAY  # inside the default 30-day window


def test_simple_two_step_conversion(db):
    db.add_event("u1", "signup", BASE)
    db.add_event("u1", "purchase", BASE + 1000)
    db.add_event("u2", "signup", BASE)  # drops at step 2
    db.conn.commit()
    res = funnel.funnel_conversion(db.conn, db.app_id, ["signup", "purchase"], now_ms=NOW)
    steps = res["steps"]
    assert steps[0]["users_reached"] == 2
    assert steps[1]["users_reached"] == 1
    assert steps[1]["conversion_pct"] == 50.0
    assert steps[1]["dropoff_pct"] == 50.0
    assert res["overall_conversion_pct"] == 50.0


def test_monotonic_requires_step2_after_step1(db):
    # purchase happens BEFORE signup -> must not count toward step 2.
    db.add_event("u3", "purchase", BASE)
    db.add_event("u3", "signup", BASE + 10_000)
    db.conn.commit()
    res = funnel.funnel_conversion(db.conn, db.app_id, ["signup", "purchase"], now_ms=NOW)
    assert res["steps"][0]["users_reached"] == 1
    assert res["steps"][1]["users_reached"] == 0


def test_step1_is_always_100_pct(db):
    db.add_event("u1", "signup", BASE)
    db.conn.commit()
    res = funnel.funnel_conversion(db.conn, db.app_id, ["signup", "purchase"], now_ms=NOW)
    assert res["steps"][0]["conversion_pct"] == 100.0


def test_zero_users_no_divide_by_zero(db):
    res = funnel.funnel_conversion(db.conn, db.app_id, ["signup", "purchase"], now_ms=NOW)
    assert res["steps"][0]["users_reached"] == 0
    assert res["steps"][1]["conversion_pct"] == 0.0
    assert res["overall_conversion_pct"] == 0.0


def test_empty_steps_rejected(db):
    with pytest.raises(ApiError):
        funnel.funnel_conversion(db.conn, db.app_id, [], now_ms=NOW)


def test_too_many_steps_rejected(db):
    with pytest.raises(ApiError):
        funnel.funnel_conversion(db.conn, db.app_id, [f"s{i}" for i in range(11)], now_ms=NOW)
