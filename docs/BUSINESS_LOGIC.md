# PulseTrack — Business Logic Specification

This document is the single source of truth for every core rule in the
platform. Formulas, inputs/outputs, and edge cases below are what the test
suites (`unit_tests/`, `API_tests/`) assert against.

## Conventions

- **Timestamps** are stored internally as integer **epoch milliseconds, UTC**.
- A **day** is the UTC calendar day derived from `ts` (`floor(ts / 86_400_000)`).
- A **week** / cohort week starts **Monday 00:00 UTC**.
- 12-hour human formatting (`h:mm:ss AM/PM`) is applied at display time only.

---

## Business Logic Summary

1. **Ingestion.** A batch is rejected wholesale only if it is not a list, is
   empty, or exceeds **2000** events; otherwise each event is validated
   independently. Per-event required fields: `event_name` (non-empty, ≤128
   chars), `ts` (int epoch-ms), `session_id`, `user_id`. Optional string
   fields: `app_version`, `platform`, `device_model`, `os_version`,
   `screen_name`. `properties` must be an object with **≤50** string keys, and
   each value must be a **JSON scalar** (string, number, boolean, or null) with
   string values **≤1024 chars**. A failing event is dropped into
   `rejected:[{index, reason}]` with a specific reason while valid siblings
   persist. **Dedup / offline sync:**
   `dedup_hash = sha256(app_id|user_id|session_id|event_name|ts)`; a UNIQUE
   partial index makes re-inserts `INSERT OR IGNORE` → counted as
   `duplicates`, so an offline client re-flushing its queue cannot
   double-count (idempotent merge). **Anomaly compensation:** events with `ts`
   in the future (`> now + skew`) or before the epoch floor (2000-01-01) are
   stored with `is_anomalous = 1` and excluded from analytics so corrupt
   clocks do not distort metrics.

2. **Sessionization.** Per `user_id` (resolved via blind index), events are
   ordered by `ts`. A new session starts on the first event or whenever the gap
   from the previous event **exceeds 30 minutes** (`gap > 1_800_000 ms`;
   exactly 30 minutes stays in the same session).
   `duration_ms = last_event_ts − first_event_ts` (single-event session ⇒ 0).

3. **Dashboard** (window `W ∈ {7, 14, 30}` days, range `[now − W, now)`):
   - **DAU(day d)** = count of DISTINCT `user_id` with ≥1 non-anomalous event on day `d`.
   - **Sessions/day(d)** = count of sessions whose `started_at` falls on day `d`.
   - **Avg session duration** = mean of `duration_ms` over sessions started in the window (rendered `m:ss`).
   - **Top-20 events** = `event_name` ordered by event count DESC over the window, limit 20.

4. **Funnel** (ordered steps `s₁..sₙ`, `n ≤ 10`): for each user, find the
   earliest `ts` of an `s₁` event = `t₁`; for step `k > 1`, the user counts
   only if they have an `sₖ` event with `ts ≥ t_{k-1}` (strict monotonic
   progression), taking the earliest such `ts` as `t_k`. `reached[k]` = number
   of users satisfying through step `k`.
   **Conversion(k) = reached[k] / reached[k−1]** (step 1 = 100%);
   **drop-off(k) = 1 − conversion(k)**. Empty `reached[k−1]` ⇒ conversion = 0
   (divide-by-zero guard). **Overall conversion = reached[n] / reached[1]**.

5. **Feature adoption.** A feature is a named set of `event_name`s. Per weekly
   bucket: **adoption ratio = unique users triggering ANY feature event /
   total active users that week** (active = users with any non-anomalous event
   that week). Range 0–1; weeks with 0 active users ⇒ 0.

6. **Retention cohorts** (weekly, Day 1..Day 14, triangular): a user's cohort =
   the week of their **first-ever** activity. Cohort size `N` = distinct users
   first-seen that week. **Cell(cohort, day d)** = (users from the cohort
   active on the calendar day `d` days after their first-seen day) / `N`, as a
   percentage. Day 1 = 100% by construction. The grid is triangular: cells
   where `first_seen_week_start + d` exceeds "today" are omitted (`None`) — the
   cohort is not old enough.

7. **Session replay.** Given a session, return its events ordered by `ts`
   ascending, each with a **12-hour** human timestamp (`h:mm:ss AM/PM`),
   `screen_name`, `event_name`, and sensitive fields masked per the **viewer's
   tier** (see masking).

8. **RBAC matrix.**

   | Principal | Read (dashboards/funnels/adoption/cohorts/replay) | Write (admin: apps/tokens/retention) | Ingest |
   |---|:---:|:---:|:---:|
   | **Admin** (cookie) | ✅ | ✅ | ❌ |
   | **Analyst** (cookie) | ✅ | ❌ (403) | ❌ |
   | **SDK token** (Bearer) | ❌ (403) | ❌ (403) | ✅ |

   Read routes require a UI session (Bearer is rejected, so an SDK token cannot
   read); ingest requires a valid Bearer token (a cookie is rejected); admin
   routes require `role = admin`.

9. **Security rules & business meaning.**
   - **Auth:** passwords ≥ 8 chars, **bcrypt**-hashed (never plaintext).
     **Lockout:** 5 consecutive failed logins lock the account for **15 min** —
     throttles credential stuffing without permanent denial.
   - **Encryption at rest:** `user_id`, `device_model`, and the `properties`
     JSON are stored **AES-256-GCM**; a separate HKDF-derived **blind index**
     (deterministic HMAC) allows grouping/joins without decrypting. **Masking**
     at display by `view_tier` (low tier sees `dev_••••1234`, admin sees full)
     — least-privilege exposure of PII.
   - **Rate limiting:** **120 requests/min** per token; exceeding it
     **blacklists** the token temporarily (HTTP 429) — protects ingest/query
     from abuse and runaway clients.
   - **CSV export:** hard **50,000-row** cap per file; cells beginning
     `= + - @` (and tab/CR) are prefixed with `'` to **neutralize spreadsheet
     formula injection** — safe analyst exports.
   - **Retention purge:** admin selects **30 / 60 / 90 / 180** days; raw events
     older than the threshold are deleted — bounds data footprint and honors
     privacy retention policy.
   - **CSRF:** double-submit token on every state-changing UI form (SDK Bearer
     exempt). **Audit log:** every auth event, config change, export, and token
     rotation is recorded with a **correlation id** for traceability.

---

## Detailed rules, inputs/outputs, edge cases

### 1. Event ingestion — `services/ingestion.py`, `validation/schemas.py`

| Aspect | Detail |
|---|---|
| Input | `app_id: int`, `events: list[dict]` (≤ 2000) |
| Output | `{accepted, rejected:[{index,reason}], rejected_count, duplicates, anomalies, received}` |
| Batch-level errors | not a list → 400; empty → 400; `> 2000` → 413 |
| Per-event validation | missing/empty required field, `ts` not int, `event_name > 128`, `> 50` properties, non-string property key, non-scalar or `> 1024`-char property value → individual rejection with reason |
| Idempotency | identical `dedup_hash` re-insert is ignored and counted as a duplicate (no double-count) |
| Anomaly | `ts > now + CLOCK_SKEW_MS` or `ts < EPOCH_FLOOR_MS` ⇒ `is_anomalous = 1`, excluded from analytics |
| Encryption on write | `user_id`, `device_model`, `properties` JSON encrypted; `user_id_bidx` blind index stored |

**Edge cases:** a batch mixing valid and invalid events persists the valid ones
and returns HTTP **207** (multi-status) with reasons; a fully valid batch
returns **200**; a re-sent batch returns 200 with `duplicates == received` and
`accepted == 0`.

### 2. Sessionization — `services/sessionizer.py`

- Pure function `_compute_sessions(rows, inactivity_ms)` groups one user's
  time-ordered events; gap **strictly greater** than 30 min opens a new session.
- Boundary: a gap of exactly `1_800_000 ms` keeps events in the same session.
- Single-event session ⇒ `duration_ms = 0`, `event_count = 1`.

### 3. Dashboard analytics — `services/analytics.py`

- All queries are parameterized by `(app_id, start_ms, end_ms)` and exclude
  `is_anomalous = 1` rows.
- `avg_session_duration` over an empty window returns `0` (no divide-by-zero).
- `top_events` is stable-ordered by count DESC then name for deterministic output.

### 4. Funnel — `services/funnel.py`

- `MAX_STEPS = 10`; more than 10 steps → 400.
- Monotonic timestamp rule prevents counting a later-step event that occurred
  before the user completed the prior step.
- A funnel where `reached[1] = 0` yields all-zero conversions (guarded).

### 5. Feature adoption — `services/adoption.py`

- Week bucket via `strftime('%Y-W%W')` on UTC.
- `adoption_ratio = adopters / active_users`; `active_users = 0` ⇒ ratio `0`.

### 6. Retention cohorts — `services/cohort.py`

- Cohort week is **Monday-aligned** (epoch day 0 is a Thursday; an offset of 3
  realigns the modulo to Monday).
- Triangular rule: `if week_start_day + offset > today_index: cell = None`.
- Day-1 cell is always `100%` (cohort vs. itself on the first day).

### 7. Session replay — `services/replay.py`

- Events decrypted then masked by viewer `view_tier`; full tier (3) sees raw
  values, lower tiers see `prefix••••suffix`.
- Timestamps formatted 12-hour (`h:mm:ss AM/PM`); ordering strictly ascending.

### 8/9. RBAC & security — `auth/`, `security/`

- Decorators: `login_required`, `role_required(*roles)`, `admin_only`,
  `analyst_read`, `api_token_required`.
- Lockout state machine: failures since the last success are counted; the
  `MAX_FAILED_LOGINS`-th consecutive failure sets `locked_until = now + 15 min`.
- Rate limiter uses a per-minute bucket (`now_ms // 60_000`); exceeding the
  limit writes a temporary blacklist entry and returns 429.
- CSV neutralization prefixes a single quote to any cell whose first character
  is one of `= + - @ \t \r`.
