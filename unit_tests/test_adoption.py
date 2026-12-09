"""Feature adoption ratio per weekly bucket."""
from pulsetrack.services import adoption, features

DAY = 86_400_000
T = 90 * DAY  # arbitrary day inside a window
NOW = T + DAY


def test_adoption_ratio_half(db):
    fid = features.create_feature(db.conn, db.app_id, "Onboarding", ["signup"])
    # Same week: u1 triggers the feature; u1 and u2 are both active.
    db.add_event("u1", "signup", T)
    db.add_event("u1", "open", T)
    db.add_event("u2", "open", T)
    db.conn.commit()
    out = adoption.feature_adoption(db.conn, fid, window_days=30, now_ms=NOW)
    assert out["feature_name"] == "Onboarding"
    assert len(out["series"]) == 1
    wk = out["series"][0]
    assert wk["adopters"] == 1
    assert wk["active_users"] == 2
    assert wk["adoption_pct"] == 50.0


def test_adoption_full(db):
    fid = features.create_feature(db.conn, db.app_id, "Core", ["open"])
    db.add_event("u1", "open", T)
    db.add_event("u2", "open", T)
    db.conn.commit()
    out = adoption.feature_adoption(db.conn, fid, window_days=30, now_ms=NOW)
    assert out["series"][0]["adoption_ratio"] == 1.0


def test_feature_requires_event(db):
    import pytest

    from pulsetrack.errors import ApiError
    with pytest.raises(ApiError):
        features.create_feature(db.conn, db.app_id, "Bad", [])


def test_duplicate_feature_rejected(db):
    features.create_feature(db.conn, db.app_id, "Dup", ["a"])
    import pytest

    from pulsetrack.errors import ApiError
    with pytest.raises(ApiError):
        features.create_feature(db.conn, db.app_id, "Dup", ["b"])
