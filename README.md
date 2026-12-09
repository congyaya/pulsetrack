# PulseTrack Analytics Platform

A self-hosted, **fully air-gapped** mobile-app behavioral analytics platform for
privacy-conscious product teams. It ingests SDK event batches, stitches
sessions, and serves dashboards, funnels, feature adoption, session replay, and
retention cohorts — with production-grade security (RBAC, bcrypt auth + lockout,
AES-256-GCM at rest, CSRF, rate limiting, audit log). Everything runs in a
single localhost process with **zero internet dependency** and SQLite as the
only datastore.

- **Stack:** Python 3.12 · Flask 3.1.3 · SQLite (stdlib) · HTMX (vendored) ·
  bcrypt 5.0.0 · cryptography 48.0.0 · waitress 3.0.2. Charts are
  server-rendered inline SVG/CSS — no JavaScript chart library.
- **Air-gap:** all Python wheels are vendored under `vendor/wheels/` and
  installed offline at image build time; HTMX is committed under
  `pulsetrack/static/vendor/`. No CDN or package index is contacted.

See [`docs/BUSINESS_LOGIC.md`](docs/BUSINESS_LOGIC.md) for exact formulas and
[`docs/TECH_STACK.md`](docs/TECH_STACK.md) for the full technology inventory.

---

## 1. Launch (canonical, one command)

```bash
docker compose up --build
```

This builds the image (installing dependencies offline from the wheelhouse),
applies the SQLite schema, generates the encryption key, seeds the bootstrap
admin and a demo app, and starts the waitress WSGI server. When it is up:

- Open the login page at <http://localhost:8000/login>
  (the root path `/` requires authentication and returns 401 until you sign in)
- Log in with the seeded admin:
  - **username:** `admin`
  - **password:** `ChangeMe123!`
- A read-only **analyst** account is always provisioned at startup (controlled
  by its own `PT_SEED_ANALYST` flag, independent of demo seeding) so the analyst
  RBAC role can be exercised immediately on any deployment:
  - **username:** `analyst`
  - **password:** `AnalystPass1`

  The analyst can read every dashboard, funnel, adoption chart, cohort, replay,
  and export, but all admin/write routes return 403.

The database, encryption key, and CSV exports persist on named Docker volumes
across restarts. The container exposes a `/healthz` readiness probe used by the
Compose healthcheck.

> Override the seeded credentials/secret via environment variables in
> `docker-compose.yml` (`PT_ADMIN_USER`, `PT_ADMIN_PASSWORD`, `PT_SECRET`,
> `PT_ANALYST_USER`, `PT_ANALYST_PASSWORD`).

## 2. Seed demo data (optional)

With the server running, drive realistic event batches through the ingest API:

```bash
python scripts/simulator.py --users 200 --days 30
```

The simulator mints an SDK token for the demo app, then POSTs batched events
concurrently (up to 500 virtual users). Watch ingest summaries in the logs
(`docker compose logs -f`). After seeding, open **Admin → Re-stitch sessions**
if you want to force a recompute (the ingest endpoint already re-stitches).

## 3. Run the test suites

A single one-click runner executes **both** the unit and API suites, prints
per-case pass/fail with failure reasons, and ends with a total/passed/failed
summary. It exits non-zero on any failure.

```bash
./run_tests.sh
```

It runs on the host (Python 3.12 with dependencies installed) or inside the
container:

```bash
docker compose run --rm pulsetrack ./run_tests.sh
```

## 4. Feature tour (manual)

Logged in as **admin**:

1. **Admin** → register an app (an SDK token is issued and shown once) → rotate
   a token (old token stops working).
2. **Dashboard** → toggle the 7 / 14 / 30-day windows (HTMX fragments) — DAU,
   sessions/day, average session duration, top-20 events.
3. **Funnels** → add/remove ordered steps and run a conversion funnel.
4. **Adoption** → define a feature (named event set) → view weekly adoption.
5. **Replay** → open a stitched session (12-hour timestamps, masked PII).
6. **Cohorts** → weekly retention triangle (Day 1..Day 14).
7. **Export** → download a CSV (50k-row cap, formula-injection-safe).

Log in as an **analyst** to confirm read-only access (write/admin routes return
a friendly 403). Trigger a malformed request to see the JSON error envelope
`{"code": N, "msg": "..."}` and an inline toast — never a stack trace.

## 5. Roles

| Role | Read dashboards | Admin (apps/tokens/retention) | Ingest events |
|---|:---:|:---:|:---:|
| **Admin** (cookie) | ✅ | ✅ | ❌ |
| **Analyst** (cookie) | ✅ | ❌ | ❌ |
| **SDK token** (Bearer) | ❌ | ❌ | ✅ |

## 6. Ingest API

```http
POST /api/ingest
Authorization: Bearer pt_<prefix>_<secret>
Content-Type: application/json

{ "events": [
  { "event_name": "signup", "ts": 1733600000000,
    "session_id": "s1", "user_id": "u1",
    "platform": "iOS", "device_model": "iPhone15,2",
    "properties": { "ab_group": "A" } }
] }
```

- Batch ≤ 2000 events; ≤ 50 properties per event.
- Returns `200` (all accepted) or `207` (partial) with
  `{accepted, rejected:[{index,reason}], duplicates, anomalies, received}`.
- Idempotent: re-sending the same batch is de-duplicated, not double-counted.

## 7. Configuration

Key environment variables (all have safe defaults — none are required):

| Variable | Default | Purpose |
|---|---|---|
| `PT_SECRET` | random per process | Flask cookie-signing secret (set a stable value in prod) |
| `PT_ADMIN_USER` / `PT_ADMIN_PASSWORD` | `admin` / `ChangeMe123!` | Seeded bootstrap admin |
| `PT_ANALYST_USER` / `PT_ANALYST_PASSWORD` | `analyst` / `AnalystPass1` | Seeded read-only analyst (provisioned at startup, independent of demo seeding) |
| `PT_SEED_ANALYST` | `true` | Provision the bootstrap analyst account at startup (independent of `PT_SEED_DEMO`) |
| `PT_SEED_DEMO` | `true` | Seed a demo app + token on first boot |
| `PT_BIND_HOST` | `127.0.0.1` | Interface the WSGI server binds to (the container sets `0.0.0.0`; Compose publishes the port on host loopback only) |
| `PT_PORT` | `8000` | HTTP port |
| `PT_COOKIE_SECURE` | `false` | Set the `Secure` flag on the auth cookie (leave off for plain-HTTP loopback) |
| `PT_RATE_LIMIT` | `120` | Requests/min per token before blacklist |
| `PT_RETENTION_DAYS` | `90` | Default purge threshold (30/60/90/180) |
| `PT_LOG_LEVEL` | `INFO` | Log verbosity |

## 8. Maintenance

```bash
# Manual retention purge (deletes events older than the configured threshold)
docker compose run --rm pulsetrack python scripts/purge_now.py

# Rebuild the offline wheelhouse after bumping pinned versions (connected host)
./scripts/build_wheelhouse.sh
```

## 9. Project layout

```
repo/
  Dockerfile  docker-compose.yml  .dockerignore  run_tests.sh
  config.py  run.py  wsgi.py  requirements.txt  pyproject.toml
  docs/        BUSINESS_LOGIC.md  TECH_STACK.md
  pulsetrack/
    __init__.py  errors.py  extensions.py  logging_config.py
    db/  security/  auth/  blueprints/  services/  validation/
    templates/  static/
  scripts/     entrypoint.sh  create_admin.py  purge_now.py  simulator.py  build_wheelhouse.sh
  unit_tests/  API_tests/
  vendor/wheels/   # offline wheelhouse (baked into the image at build)
```

## 10. Security notes

- Passwords are bcrypt-hashed; 5 failed logins lock an account for 15 minutes.
- `user_id`, `device_model`, and event properties are AES-256-GCM encrypted at
  rest; a deterministic blind index enables analytics without decryption.
- PII is masked by viewer tier on display.
- All state-changing UI forms carry a CSRF token; SDK Bearer calls are exempt.
- Every auth event, config change, export, and token rotation is written to the
  audit log with a correlation id (also echoed in the `X-Correlation-Id`
  response header).
