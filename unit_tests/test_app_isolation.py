"""Cross-app data isolation: one app's events must never bleed into another
app's dashboard metrics, funnels, feature adoption, cohorts, or replay."""
import time

import pytest

from pulsetrack.errors import ApiError
from pulsetrack.services import (adoption, analytics, cohort, features,
                                 funnel, replay, sessionizer)

NOW = int(time.time() * 1000)
TS_A = NOW - 86_400_000  # 1 day ago
TS_B = NOW - 86_400_000


def _second_app(db, name="App B"):
    cur = db.conn.execute(
        "INSERT INTO apps (name, platform, created_at) VALUES (?, 'Android', 0)", (name,)
    )
    return cur.lastrowid


def _seed_two_apps(db):
    """App A (db.app_id) gets 'alpha_only'/'alpha-user'; App B gets 'beta_only'."""
    app_b = _second_app(db)
    db.add_event("alpha-user", "alpha_only", TS_A)
    db.add_event("beta-user", "beta_only", TS_B, app_id=app_b)
    db.conn.commit()
    return db.app_id, app_b


def test_dashboard_metrics_isolated(db):
    app_a, app_b = _seed_two_apps(db)
    start, end = analytics.window_range(30, now_ms=NOW)

    a_events = {r["event_name"] for r in analytics.top_events(db.conn, app_a, start, end)}
    b_events = {r["event_name"] for r in analytics.top_events(db.conn, app_b, start, end)}
    assert a_events == {"alpha_only"}
    assert b_events == {"beta_only"}

    # Active-user counts never aggregate across apps.
    assert analytics.total_active_users(db.conn, app_a, start, end) == 1
    assert analytics.total_active_users(db.conn, app_b, start, end) == 1


def test_funnel_isolated(db):
    app_a, _ = _seed_two_apps(db)
    # App A never reaches a step defined by App B's event.
    reached_foreign = funnel.funnel_conversion(
        db.conn, app_a, ["beta_only"], window_days=30, now_ms=NOW)
    assert reached_foreign["steps"][0]["users_reached"] == 0
    # App A does reach its own event.
    reached_own = funnel.funnel_conversion(
        db.conn, app_a, ["alpha_only"], window_days=30, now_ms=NOW)
    assert reached_own["steps"][0]["users_reached"] == 1


def test_adoption_isolated(db):
    app_a, _ = _seed_two_apps(db)
    # A feature on App A keyed to App B's event must see zero adopters.
    fid = features.create_feature(db.conn, app_a, "Foreign", ["beta_only"])
    db.conn.commit()
    data = adoption.feature_adoption(db.conn, fid, window_days=30, now_ms=NOW)
    assert all(s["adopters"] == 0 for s in data["series"])


def test_cohort_isolated(db):
    app_a, _ = _seed_two_apps(db)
    grid = cohort.retention_triangle(db.conn, app_a, now_ms=NOW)
    # Only App A's single user is counted in App A's cohorts.
    assert sum(c["size"] for c in grid["cohorts"]) == 1


def test_replay_isolated(db):
    app_a, app_b = _seed_two_apps(db)
    sessionizer.stitch_for_app(db.conn, app_a)
    sessionizer.stitch_for_app(db.conn, app_b)
    db.conn.commit()

    key_b = db.conn.execute(
        "SELECT session_key FROM sessions WHERE app_id = ?", (app_b,)
    ).fetchone()["session_key"]

    # App B's session key is invisible when scoped to App A.
    with pytest.raises(ApiError) as exc:
        replay.session_stream(db.conn, app_a, key_b, 3)
    assert exc.value.code == 404
