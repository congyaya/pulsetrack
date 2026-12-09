"""Session replay service: masking by view tier, chronological ordering,
12-hour timestamp formatting, and the missing-session error path."""
import pytest

from pulsetrack.errors import ApiError
from pulsetrack.services import replay, sessionizer

MIN = 60_000
# 1970-01-01 15:07:45 UTC -> "3:07:45 PM" on a 12-hour clock.
BASE_TS = (15 * 3600 + 7 * 60 + 45) * 1000

ADMIN_TIER = 3
ANALYST_TIER = 1


def _stitch_one_session(db, user_id="user-12345"):
    """Create one stitched session and return its session_key."""
    count = sessionizer.stitch_for_app(db.conn, db.app_id)
    assert count == 1
    return db.conn.execute(
        "SELECT session_key FROM sessions WHERE app_id = ?", (db.app_id,)
    ).fetchone()["session_key"]


def test_chronological_ordering(db):
    # Insert out of timestamp order; the stream must come back ascending by ts.
    db.add_event("user-12345", "checkout", BASE_TS + 2 * MIN)
    db.add_event("user-12345", "app_open", BASE_TS)
    db.add_event("user-12345", "view_item", BASE_TS + 1 * MIN)
    db.conn.commit()

    key = _stitch_one_session(db)
    stream = replay.session_stream(db.conn, db.app_id, key, ADMIN_TIER)

    names = [e["event_name"] for e in stream["events"]]
    assert names == ["app_open", "view_item", "checkout"]


def test_twelve_hour_timestamp_format(db):
    db.add_event("user-12345", "app_open", BASE_TS)
    db.conn.commit()

    key = _stitch_one_session(db)
    stream = replay.session_stream(db.conn, db.app_id, key, ADMIN_TIER)

    assert stream["events"][0]["time_label"] == "3:07:45 PM"
    assert stream["started_label"] == "3:07:45 PM"


def test_admin_tier_sees_unmasked_values(db):
    db.add_event("user-12345", "app_open", BASE_TS, device_model="Pixel 8 Pro")
    db.conn.commit()

    key = _stitch_one_session(db)
    stream = replay.session_stream(db.conn, db.app_id, key, ADMIN_TIER)

    # Full tier (admin) reveals the raw PII fields.
    assert stream["user"] == "user-12345"
    assert stream["events"][0]["device_model"] == "Pixel 8 Pro"


def test_analyst_tier_masks_values(db):
    db.add_event("user-12345", "app_open", BASE_TS, device_model="Pixel 8 Pro")
    db.conn.commit()

    key = _stitch_one_session(db)
    stream = replay.session_stream(db.conn, db.app_id, key, ANALYST_TIER)

    # Restricted tier (analyst) never sees the raw user id or device model.
    assert stream["user"] != "user-12345"
    assert "•" in stream["user"]  # bullet masking character
    assert stream["events"][0]["device_model"] != "Pixel 8 Pro"


def test_missing_session_raises_404(db):
    with pytest.raises(ApiError) as exc:
        replay.session_stream(db.conn, db.app_id, "does-not-exist", ADMIN_TIER)
    assert exc.value.code == 404
