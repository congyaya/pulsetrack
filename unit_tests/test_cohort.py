"""Retention cohorts: triangular shape, Day-1 = 100%, per-cell ratio."""
from pulsetrack.services import cohort

DAY = 86_400_000
# Epoch day 4 (1970-01-05) is a Monday -> its own week start.
MONDAY = 4
NOW = 20 * DAY  # today_idx = 20, old enough to realize all 14 columns


def _at(day_idx, frac_ms=1000):
    return day_idx * DAY + frac_ms


def test_day1_is_100_percent(db):
    db.add_event("u1", "open", _at(MONDAY))
    db.conn.commit()
    grid = cohort.retention_triangle(db.conn, db.app_id, days=14, now_ms=NOW)
    assert len(grid["cohorts"]) == 1
    c = grid["cohorts"][0]
    assert c["size"] == 1
    assert c["cells"][0] == 100.0  # Day 1


def test_cell_ratio_partial(db):
    # Two users in the same Monday cohort. u1 active again on Day 2; u2 not.
    db.add_event("u1", "open", _at(MONDAY))
    db.add_event("u1", "open", _at(MONDAY + 1))
    db.add_event("u2", "open", _at(MONDAY))
    db.conn.commit()
    grid = cohort.retention_triangle(db.conn, db.app_id, days=14, now_ms=NOW)
    c = grid["cohorts"][0]
    assert c["size"] == 2
    assert c["cells"][0] == 100.0   # Day 1: both active
    assert c["cells"][1] == 50.0    # Day 2: only u1
    assert c["cells"][2] == 0.0     # Day 3: neither


def test_triangular_future_cells_are_none(db):
    # Cohort starts very recently -> later columns are in the future (None).
    recent_monday = MONDAY  # week_start
    today = (MONDAY + 2) * DAY  # only offsets 0,1,2 realized
    db.add_event("u1", "open", _at(recent_monday))
    db.conn.commit()
    grid = cohort.retention_triangle(db.conn, db.app_id, days=14, now_ms=today)
    cells = grid["cohorts"][0]["cells"]
    assert cells[0] is not None      # Day 1 realized
    assert cells[2] is not None      # Day 3 (offset 2) realized exactly today
    assert cells[3] is None          # Day 4 (offset 3) still in the future


def test_no_events_empty_grid(db):
    grid = cohort.retention_triangle(db.conn, db.app_id, days=14, now_ms=NOW)
    assert grid["cohorts"] == []
