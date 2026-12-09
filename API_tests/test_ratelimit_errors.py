"""Rate limiting (429 + blacklist) and the central JSON error contract."""


def test_rate_limit_blocks_after_threshold(client):
    # /api/health is rate-limited by client IP. Exceed 120/min -> 429.
    limit = client.application.config["RATE_LIMIT_PER_MINUTE"]
    saw_429 = False
    for _ in range(limit + 15):
        resp = client.get("/api/health")
        if resp.status_code == 429:
            saw_429 = True
            break
    assert saw_429
    body = resp.get_json()
    assert body["code"] == 429
    assert "msg" in body


def test_api_404_returns_json_envelope(client):
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    body = resp.get_json()
    assert body is not None
    assert body["code"] == 404
    assert "msg" in body
    assert "correlation_id" in body


def test_correlation_id_header_present(client):
    resp = client.get("/api/health")
    assert resp.headers.get("X-Correlation-Id")


def test_security_headers_present(client):
    resp = client.get("/api/health")
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "DENY"
