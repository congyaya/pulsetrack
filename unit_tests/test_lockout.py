"""Account lockout state machine and ingestion/dedup behavior."""
from pulsetrack.auth import session as session_svc
from pulsetrack.security import passwords
from pulsetrack.services import ingestion

CFG = dict(max_failures=5, lockout_minutes=15)


def _make_user(db, username="alice", password="password1"):
    db.conn.execute(
        "INSERT INTO users (username, password_hash, role, view_tier, created_at) "
        "VALUES (?, ?, 'analyst', 1, 0)",
        (username, passwords.hash_password(password)),
    )
    db.conn.commit()


def test_correct_password_succeeds(db):
    _make_user(db)
    res = session_svc.authenticate(db.conn, "alice", "password1", **CFG)
    assert res["ok"] is True


def test_four_failures_then_success(db):
    _make_user(db)
    for _ in range(4):
        r = session_svc.authenticate(db.conn, "alice", "wrong", **CFG)
        assert r["ok"] is False and r["reason"] == "bad_credentials"
    # 5th attempt with the correct password should still work (not yet locked).
    r = session_svc.authenticate(db.conn, "alice", "password1", **CFG)
    assert r["ok"] is True


def test_fifth_failure_locks(db):
    _make_user(db)
    for _ in range(4):
        session_svc.authenticate(db.conn, "alice", "wrong", **CFG)
    fifth = session_svc.authenticate(db.conn, "alice", "wrong", **CFG)
    assert fifth["reason"] == "locked"
    # Even the correct password is now rejected while locked.
    after = session_svc.authenticate(db.conn, "alice", "password1", **CFG)
    assert after["ok"] is False and after["reason"] == "locked"
    assert session_svc.is_locked(db.conn, "alice") is not None


def test_unknown_user_does_not_crash(db):
    res = session_svc.authenticate(db.conn, "ghost", "whatever", **CFG)
    assert res["ok"] is False


# -- Ingestion service-level behavior ----------------------------------------
ICFG = dict(max_batch=2000, clock_skew_ms=5 * 60 * 1000, epoch_floor_ms=946684800000)
NOW = 1_700_000_000_000


def _event(**over):
    base = {"event_name": "open", "ts": NOW, "session_id": "s1", "user_id": "u1"}
    base.update(over)
    return base


def test_ingest_accepts_valid_and_rejects_invalid(db):
    res = ingestion.ingest_batch(
        db.conn, db.app_id,
        [_event(), {"event_name": "bad"}],  # second missing required fields
        **ICFG,
    )
    assert res["accepted"] == 1
    assert res["rejected_count"] == 1
    assert res["rejected"][0]["index"] == 1


def test_ingest_dedup_idempotent(db):
    batch = [_event()]
    first = ingestion.ingest_batch(db.conn, db.app_id, batch, **ICFG)
    second = ingestion.ingest_batch(db.conn, db.app_id, batch, **ICFG)
    assert first["accepted"] == 1
    assert second["accepted"] == 0
    assert second["duplicates"] == 1


def test_ingest_flags_future_anomaly(db):
    res = ingestion.ingest_batch(
        db.conn, db.app_id, [_event(ts=NOW + 10 * 365 * 86_400_000)], **ICFG
    )
    assert res["anomalies"] == 1


def test_ingest_oversized_batch_raises(db):
    from pulsetrack.errors import ApiError
    import pytest
    with pytest.raises(ApiError):
        ingestion.ingest_batch(db.conn, db.app_id, [_event()] * 2001, **ICFG)
