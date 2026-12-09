"""Rate-limit edge cases: per-token scoping and blacklist expiry.

These complement the existing IP-based 429 path test. They assert that the
limiter is keyed per principal (so a token has its own budget, distinct from an
IP) and that the temporary blacklist expires on a controlled clock - using an
injected time source rather than real sleeps for determinism.
"""
from pulsetrack.security import ratelimit


def test_rate_limit_is_token_scoped(db, monkeypatch):
    # Freeze the clock so all calls land in the same minute bucket.
    monkeypatch.setattr(ratelimit, "_now_ms", lambda: 60_000_000)
    conn = db.conn
    limit = 3

    # token:1 is allowed up to the limit, then blocked on the breaching call.
    assert ratelimit.check_and_increment(conn, "token:1", limit, 5) is True
    assert ratelimit.check_and_increment(conn, "token:1", limit, 5) is True
    assert ratelimit.check_and_increment(conn, "token:1", limit, 5) is True
    assert ratelimit.check_and_increment(conn, "token:1", limit, 5) is False

    # A different token keeps its own budget (per-token, not a shared counter).
    assert ratelimit.check_and_increment(conn, "token:2", limit, 5) is True
    assert ratelimit.is_blacklisted(conn, "token:1") is True
    assert ratelimit.is_blacklisted(conn, "token:2") is False


def test_rate_limit_distinguishes_token_from_ip(db, monkeypatch):
    monkeypatch.setattr(ratelimit, "_now_ms", lambda: 60_000_000)
    conn = db.conn
    limit = 2

    # Exhaust an IP principal.
    ratelimit.check_and_increment(conn, "ip:127.0.0.1", limit, 5)
    ratelimit.check_and_increment(conn, "ip:127.0.0.1", limit, 5)
    assert ratelimit.check_and_increment(conn, "ip:127.0.0.1", limit, 5) is False
    assert ratelimit.is_blacklisted(conn, "ip:127.0.0.1") is True

    # The token principal is independent and still has its full budget.
    assert ratelimit.is_blacklisted(conn, "token:1") is False
    assert ratelimit.check_and_increment(conn, "token:1", limit, 5) is True


def test_blacklist_expires_with_controlled_time(db, monkeypatch):
    conn = db.conn
    clock = {"t": 1_000_000_000_000}
    monkeypatch.setattr(ratelimit, "_now_ms", lambda: clock["t"])
    limit = 2

    # Breach the limit -> blacklisted for 5 minutes from "now".
    ratelimit.check_and_increment(conn, "token:9", limit, 5)
    ratelimit.check_and_increment(conn, "token:9", limit, 5)
    assert ratelimit.check_and_increment(conn, "token:9", limit, 5) is False
    assert ratelimit.is_blacklisted(conn, "token:9") is True

    # Advance the injected clock past the cooldown: the entry expires and clears.
    clock["t"] += 5 * 60_000 + 1
    assert ratelimit.is_blacklisted(conn, "token:9") is False
    remaining = conn.execute(
        "SELECT COUNT(*) AS c FROM blacklist WHERE principal = 'token:9'"
    ).fetchone()["c"]
    assert remaining == 0
