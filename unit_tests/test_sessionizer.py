"""Sessionizer: 30-minute inactivity boundary, single events, interleaving."""
from pulsetrack.services import sessionizer

MIN = 60_000
INACTIVITY = sessionizer.INACTIVITY_MS  # 30 min


def _rows(pairs):
    # pairs: list of (user_bidx, ts)
    return [{"user_id_bidx": u, "ts": t} for u, t in pairs]


def test_single_event_session_zero_duration():
    out = sessionizer._compute_sessions(_rows([("u", 1000)]), INACTIVITY)
    assert len(out) == 1
    assert out[0]["event_count"] == 1
    assert out[0]["started_at"] == out[0]["ended_at"] == 1000


def test_gap_exactly_30_min_stays_same_session():
    rows = _rows([("u", 0), ("u", INACTIVITY)])  # gap == 30 min exactly
    out = sessionizer._compute_sessions(rows, INACTIVITY)
    assert len(out) == 1
    assert out[0]["event_count"] == 2


def test_gap_over_30_min_splits():
    rows = _rows([("u", 0), ("u", INACTIVITY + 1)])  # gap > 30 min
    out = sessionizer._compute_sessions(rows, INACTIVITY)
    assert len(out) == 2
    assert all(s["event_count"] == 1 for s in out)


def test_consecutive_within_window_one_session():
    rows = _rows([("u", 0), ("u", 5 * MIN), ("u", 10 * MIN)])
    out = sessionizer._compute_sessions(rows, INACTIVITY)
    assert len(out) == 1
    assert out[0]["event_count"] == 3
    assert out[0]["ended_at"] == 10 * MIN


def test_interleaved_users_independent_sessions():
    # stitch_for_app feeds rows grouped by user (ORDER BY user_id_bidx, ts);
    # _compute_sessions relies on that grouping.
    rows = _rows([("a", 0), ("a", 2000), ("b", 1000), ("b", 3000)])
    out = sessionizer._compute_sessions(rows, INACTIVITY)
    by_user = {s["user_id_bidx"]: s for s in out}
    assert len(out) == 2
    assert by_user["a"]["event_count"] == 2
    assert by_user["b"]["event_count"] == 2


def test_stitch_persists_sessions(db):
    db.add_event("u1", "a", 0)
    db.add_event("u1", "b", 5 * MIN)
    db.add_event("u1", "c", 60 * MIN)  # > 30 min gap -> new session
    db.conn.commit()
    count = sessionizer.stitch_for_app(db.conn, db.app_id)
    assert count == 2
    rows = db.conn.execute(
        "SELECT duration_ms, event_count FROM sessions WHERE app_id=? ORDER BY started_at",
        (db.app_id,),
    ).fetchall()
    assert rows[0]["event_count"] == 2
    assert rows[0]["duration_ms"] == 5 * MIN
    assert rows[1]["event_count"] == 1
