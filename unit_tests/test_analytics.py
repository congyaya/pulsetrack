"""Dashboard analytics math against hand-computed fixtures."""
from pulsetrack.services import analytics, sessionizer

DAY = 86_400_000
MIN = 60_000
FULL_RANGE = (0, 100 * DAY)


def test_dau_distinct_users_per_day(db):
    # Day 1: u1, u2 active. Day 2: u1 active.
    db.add_event("u1", "open", 1 * DAY + 1000)
    db.add_event("u2", "open", 1 * DAY + 2000)
    db.add_event("u1", "open", 2 * DAY + 1000)
    db.conn.commit()
    series = analytics.dau(db.conn, db.app_id, *FULL_RANGE)
    by_day = {r["day"]: r["dau"] for r in series}
    assert by_day["1970-01-02"] == 2
    assert by_day["1970-01-03"] == 1


def test_dau_excludes_anomalous(db):
    db.add_event("u1", "open", 1 * DAY)
    db.add_event("u2", "open", 1 * DAY, anomalous=1)
    db.conn.commit()
    series = analytics.dau(db.conn, db.app_id, *FULL_RANGE)
    assert series[0]["dau"] == 1


def test_top_events_ordered_by_count(db):
    for _ in range(3):
        db.add_event("u1", "click", 1 * DAY)
    db.add_event("u1", "view", 1 * DAY)
    db.add_event("u2", "view", 1 * DAY)
    db.conn.commit()
    top = analytics.top_events(db.conn, db.app_id, *FULL_RANGE)
    assert top[0] == {"event_name": "click", "count": 3}
    assert top[1] == {"event_name": "view", "count": 2}


def test_top_events_limit(db):
    for i in range(5):
        db.add_event("u1", f"e{i}", 1 * DAY)
    db.conn.commit()
    top = analytics.top_events(db.conn, db.app_id, *FULL_RANGE, limit=2)
    assert len(top) == 2


def test_total_active_users_distinct(db):
    db.add_event("u1", "a", 1 * DAY)
    db.add_event("u1", "b", 1 * DAY)
    db.add_event("u2", "a", 1 * DAY)
    db.conn.commit()
    assert analytics.total_active_users(db.conn, db.app_id, *FULL_RANGE) == 2


def test_avg_session_duration_empty_is_zero(db):
    assert analytics.avg_session_duration(db.conn, db.app_id, *FULL_RANGE) == 0.0


def test_avg_session_duration_after_stitch(db):
    # One user, two events 10 min apart -> single session, duration 10 min.
    db.add_event("u1", "a", 1 * DAY)
    db.add_event("u1", "b", 1 * DAY + 10 * MIN)
    db.conn.commit()
    sessionizer.stitch_for_app(db.conn, db.app_id)
    avg = analytics.avg_session_duration(db.conn, db.app_id, *FULL_RANGE)
    assert avg == float(10 * MIN)


def test_dashboard_summary_shape(db):
    db.add_event("u1", "open", 1 * DAY)
    db.conn.commit()
    sessionizer.stitch_for_app(db.conn, db.app_id)
    summary = analytics.dashboard_summary(db.conn, db.app_id, 30, now_ms=2 * DAY)
    assert summary["window_days"] == 30
    assert "dau_series" in summary and "top_events" in summary
    assert summary["active_users"] == 1


def test_format_duration():
    assert analytics._format_duration(0) == "0m 00s"
    assert analytics._format_duration(90_000) == "1m 30s"
