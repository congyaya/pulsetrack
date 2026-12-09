# PulseTrack — Technology Stack Inventory

Every technology used by the platform, with its pinned version, role, and how
it is provided offline. The platform is **fully air-gapped**: all third-party
Python packages install from the vendored wheelhouse (`vendor/wheels/`) at image
build time, and HTMX is committed into the repo. No CDN or package index is
contacted at build or run time.

## Technology Stack Summary

| Layer | Technology | Version | Role / Purpose | Offline install |
|---|---|---|---|---|
| **Language / runtime** | Python | 3.12 (image `python:3.12-slim`) | Sole implementation language/runtime | base image |
| **Web framework** | Flask | 3.1.3 | Routing, app factory, blueprints, Jinja rendering | wheelhouse |
| **WSGI server** | waitress | 3.0.2 | Production WSGI server inside the container (`run.py`) | wheelhouse |
| **Templating** | Jinja2 | 3.1.6 (Flask dep) | Server-rendered pages + HTMX partial fragments; autoescape on | wheelhouse |
| **Frontend interactivity** | HTMX | 1.9.12, **vendored** `static/vendor/htmx.min.js` | Partial-page updates (dashboard windows, funnel steps, replay) without full reloads — no CDN | committed in repo |
| **Charts / UI** | Inline SVG + hand-written CSS (`app.css`) | n/a | Server-rendered bar/funnel/cohort charts + design system; **no JS chart lib** | n/a (in repo) |
| **Data layer** | SQLite via stdlib `sqlite3` | stdlib (Python 3.12) | Sole persistence; WAL journal, foreign_keys on, busy_timeout | stdlib |
| **Password hashing** | bcrypt | 5.0.0 | Salted password hashing (≥ 8-char policy) | wheelhouse |
| **Crypto** | cryptography | 48.0.0 | AES-256-GCM field encryption, HKDF key derivation, HMAC blind index | wheelhouse |
| **Security (own code)** | CSRF (double-submit), rate limiter, audit log | in-repo | Built on stdlib `secrets`/`hmac`; 120 req/min + blacklist; correlation-id audit | n/a |
| **Testing** | pytest | 8.3.4 | Unit + API suites (`unit_tests/`, `API_tests/`), run by `run_tests.sh` | wheelhouse |
| **HTTP client (tests/sim)** | requests | 2.32.5 | Available for API tests; simulator uses stdlib `urllib` | wheelhouse |
| **Containerization** | Docker + Docker Compose | engine-provided | `docker compose up --build` canonical launch; multi-stage build bakes wheelhouse | n/a |
| **Build / packaging** | pip wheelhouse (`vendor/wheels/`), `pyproject.toml`, `requirements.txt` | pip (image) | Offline `pip install --no-index --find-links` at image build | n/a |
| **Stdlib components** | `logging`, `csv`, `hashlib`, `secrets`, `hmac`, `sqlite3`, `json`, `datetime`, `uuid`, `concurrent.futures`, `urllib` | stdlib | Logging, CSV export, dedup hashing, token/key randomness, blind-index HMAC, persistence, JSON props, timestamps, correlation ids, simulator concurrency/HTTP | stdlib |

## Transitive dependencies (also vendored)

These wheels are present in `vendor/wheels/` so the offline install resolves
with `--no-index`:

`blinker`, `certifi`, `cffi`, `charset-normalizer`, `click`, `idna`,
`iniconfig`, `itsdangerous`, `Jinja2`, `MarkupSafe`, `packaging`, `pluggy`,
`pycparser`, `urllib3`, `Werkzeug` — alongside the direct dependencies
`Flask`, `waitress`, `bcrypt`, `cryptography`, `pytest`, `requests`.

## `requirements.txt` (pinned, exact)

```
Flask==3.1.3
waitress==3.0.2
bcrypt==5.0.0
cryptography==48.0.0
pytest==8.3.4
requests==2.32.5
```

All resolve offline from `vendor/wheels/` at image build time
(`pip install --no-index --find-links=vendor/wheels -r requirements.txt`).

## Offline / air-gap guarantees

- **Build time:** the Docker builder stage installs exclusively with
  `--no-index --find-links=/wheels`. If the wheelhouse is incomplete the build
  fails fast rather than reaching the network.
- **Run time:** no outbound calls. SQLite is a local file; the encryption key
  is generated locally; HTMX is served from `static/vendor/`.
- **Regenerating the wheelhouse** (only when bumping versions) requires a
  connected host and `scripts/build_wheelhouse.sh`.

## Where each piece lives

| Concern | Path |
|---|---|
| App factory / middleware | `pulsetrack/__init__.py` |
| Configuration | `config.py` |
| DB connection / schema / migrate / seed | `pulsetrack/db/` |
| Security primitives | `pulsetrack/security/` |
| Auth (sessions, decorators, routes) | `pulsetrack/auth/` |
| Feature routes | `pulsetrack/blueprints/<feature>/` |
| Business logic / analytics | `pulsetrack/services/` |
| Validation | `pulsetrack/validation/` |
| Templates / static | `pulsetrack/templates/`, `pulsetrack/static/` |
| Container / launch | `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh` |
| Tests | `unit_tests/`, `API_tests/`, `run_tests.sh` |
