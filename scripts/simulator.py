"""Load/seed simulator: drive realistic event batches through the ingest API.

Spawns up to 500 concurrent virtual users (thread pool), each POSTing batched
events with a valid SDK Bearer token over a configurable date range. Useful for
populating demo data and exercising the ingest path under concurrency.

Example:
    python scripts/simulator.py --token pt_xxx_yyy --users 200 --days 30

If --token is omitted the script reads the demo token from the seeded database.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, ".")

EVENT_FLOW = [
    "app_open", "signup", "tutorial_start", "tutorial_complete",
    "view_product", "add_to_cart", "checkout", "purchase",
]
SCREENS = ["Home", "Onboarding", "Catalog", "ProductDetail", "Cart", "Checkout"]
PLATFORMS = ["iOS", "Android"]
DEVICES = ["iPhone15,2", "iPhone14,5", "Pixel 8", "Galaxy S23", "OnePlus 11"]
OS_VERSIONS = ["17.2", "16.6", "14", "13"]
MS_PER_DAY = 86_400_000

MAX_VUS = 500


def _resolve_token() -> str:
    """Read the most recent active demo SDK token from the database.

    Only the token hash is stored, so we cannot recover an existing secret;
    instead we mint a fresh token for the demo app. Requires DB access.
    """
    from config import Config
    from pulsetrack.db import connection as db_connection
    from pulsetrack.db.migrate import ensure_database
    from pulsetrack.extensions import init_crypto
    from pulsetrack.services import apps as apps_svc

    cfg = Config()
    ensure_database(cfg.DB_PATH, cfg.SCHEMA_PATH)
    init_crypto(cfg.KEY_PATH)
    conn = db_connection.connect(cfg.DB_PATH)
    try:
        row = conn.execute(
            "SELECT id FROM apps WHERE name = ? ", ("Demo Mobile App",)
        ).fetchone()
        if row is None:
            raise SystemExit("No demo app found; run the app once to seed it.")
        token = apps_svc.create_token(conn, row["id"])
        conn.commit()
        return token["token"]
    finally:
        conn.close()


def _make_batch(user_id: str, day_start_ms: int, rng: random.Random) -> list:
    """Generate a plausible session of events for one user on one day."""
    session_id = f"sess-{user_id}-{rng.randint(1, 9999)}"
    ts = day_start_ms + rng.randint(0, MS_PER_DAY - 1)
    platform = rng.choice(PLATFORMS)
    device = rng.choice(DEVICES)
    osv = rng.choice(OS_VERSIONS)
    n = rng.randint(2, len(EVENT_FLOW))
    events = []
    for name in EVENT_FLOW[:n]:
        ts += rng.randint(1_000, 120_000)  # 1s..2min between events
        events.append({
            "event_name": name,
            "ts": ts,
            "session_id": session_id,
            "user_id": user_id,
            "app_version": "2.1.0",
            "platform": platform,
            "device_model": device,
            "os_version": osv,
            "screen_name": rng.choice(SCREENS),
            "properties": {"step": name, "ab_group": rng.choice(["A", "B"])},
        })
    return events


def _post(url: str, token: str, events: list, timeout: float) -> int:
    body = json.dumps({"events": events}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:  # noqa: PERF203
        return exc.code
    except Exception:  # noqa: BLE001
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PulseTrack ingest simulator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--token", default=None, help="SDK Bearer token (else minted from DB)")
    parser.add_argument("--users", type=int, default=200)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    concurrency = max(1, min(args.concurrency, MAX_VUS))
    token = args.token or _resolve_token()
    url = args.base_url.rstrip("/") + "/api/ingest"
    rng = random.Random(args.seed)

    # Build a deterministic work list of (user, day) batches.
    now_day_start = (int(time.time() * 1000) // MS_PER_DAY) * MS_PER_DAY
    jobs = []
    for u in range(args.users):
        user_id = f"user-{u:05d}"
        active_days = rng.sample(range(args.days), k=rng.randint(1, args.days))
        for d in active_days:
            day_start = now_day_start - d * MS_PER_DAY
            jobs.append(_make_batch(user_id, day_start, rng))

    print(f"[simulator] {len(jobs)} batches across {args.users} users, "
          f"concurrency={concurrency} -> {url}")

    accepted = 0
    failed = 0
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_post, url, token, batch, args.timeout) for batch in jobs]
        for fut in as_completed(futures):
            status = fut.result()
            if status in (200, 207):
                accepted += 1
            else:
                failed += 1

    print(f"[simulator] done: ok={accepted} failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
