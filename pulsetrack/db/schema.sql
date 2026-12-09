-- PulseTrack Analytics Platform - full SQLite schema (DDL).
-- Timestamps are INTEGER epoch-milliseconds UTC. Encrypted columns are opaque
-- BLOBs (keyid || nonce || ciphertext || tag). Each searchable encrypted field
-- has a parallel deterministic HMAC blind-index (*_bidx) column so analytics
-- can group/join without decryption.

CREATE TABLE IF NOT EXISTS schema_version (
    version     INTEGER NOT NULL,
    applied_at  INTEGER NOT NULL
);

-- Users (platform operators) -------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin', 'analyst')),
    view_tier     INTEGER NOT NULL DEFAULT 1,  -- 1=restricted (masked), 3=full
    created_at    INTEGER NOT NULL
);

-- Login attempt tracking (drives 5-fail / 15-min lockout) --------------------
CREATE TABLE IF NOT EXISTS login_attempts (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    username  TEXT NOT NULL,
    ts        INTEGER NOT NULL,
    success   INTEGER NOT NULL,
    ip        TEXT
);
CREATE INDEX IF NOT EXISTS idx_login_attempts_user_ts
    ON login_attempts (username, ts);

CREATE TABLE IF NOT EXISTS account_locks (
    username     TEXT PRIMARY KEY,
    locked_until INTEGER NOT NULL
);

-- Server-side UI sessions ----------------------------------------------------
CREATE TABLE IF NOT EXISTS web_sessions (
    id          TEXT PRIMARY KEY,            -- 256-bit random hex
    user_id     INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    csrf_secret TEXT NOT NULL,
    created_at  INTEGER NOT NULL,
    expires_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_web_sessions_user ON web_sessions (user_id);

-- Registered mobile applications --------------------------------------------
CREATE TABLE IF NOT EXISTS apps (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    platform   TEXT,
    created_at INTEGER NOT NULL
);

-- SDK API tokens (only the HMAC of the secret is stored) ---------------------
CREATE TABLE IF NOT EXISTS sdk_tokens (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id     INTEGER NOT NULL REFERENCES apps (id) ON DELETE CASCADE,
    prefix     TEXT NOT NULL,               -- display prefix, e.g. pt_ab12cd34
    token_hash TEXT NOT NULL UNIQUE,        -- HMAC-SHA256 of the secret
    created_at INTEGER NOT NULL,
    revoked_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_sdk_tokens_app ON sdk_tokens (app_id);

-- Raw events (hot table) -----------------------------------------------------
CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id        INTEGER NOT NULL REFERENCES apps (id) ON DELETE CASCADE,
    event_name    TEXT NOT NULL,
    ts            INTEGER NOT NULL,         -- client event time (epoch ms)
    session_id    TEXT NOT NULL,            -- client-provided session id
    user_id_enc   BLOB NOT NULL,            -- AES-256-GCM
    user_id_bidx  TEXT NOT NULL,            -- HMAC blind index for grouping
    app_version   TEXT,
    platform      TEXT,
    device_model_enc BLOB,                  -- AES-256-GCM
    os_version    TEXT,
    screen_name   TEXT,
    properties_enc BLOB,                    -- AES-256-GCM of JSON blob
    ingested_at   INTEGER NOT NULL,
    dedup_hash    TEXT,
    is_anomalous  INTEGER NOT NULL DEFAULT 0
);
-- Required composite index on (user, timestamp) for time-series per user.
CREATE INDEX IF NOT EXISTS idx_events_user_ts ON events (user_id_bidx, ts);
-- App-scoped time-series for DAU / sessions / duration.
CREATE INDEX IF NOT EXISTS idx_events_app_ts ON events (app_id, ts);
-- Funnel / adoption filtering by event name.
CREATE INDEX IF NOT EXISTS idx_events_name_ts ON events (event_name, ts);
-- Partial index example for a high-value funnel event.
CREATE INDEX IF NOT EXISTS idx_events_signup ON events (app_id, ts)
    WHERE event_name = 'signup';
-- Idempotent incremental-sync conflict merge.
CREATE UNIQUE INDEX IF NOT EXISTS idx_events_dedup
    ON events (app_id, dedup_hash) WHERE dedup_hash IS NOT NULL;

-- Stitched analytics sessions ------------------------------------------------
CREATE TABLE IF NOT EXISTS sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id       INTEGER NOT NULL REFERENCES apps (id) ON DELETE CASCADE,
    session_key  TEXT NOT NULL,             -- deterministic stitch key
    user_id_bidx TEXT NOT NULL,
    started_at   INTEGER NOT NULL,
    ended_at     INTEGER NOT NULL,
    event_count  INTEGER NOT NULL,
    duration_ms  INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_key ON sessions (app_id, session_key);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id_bidx, started_at);
CREATE INDEX IF NOT EXISTS idx_sessions_app_started ON sessions (app_id, started_at);

-- Features (named collections of events) -------------------------------------
CREATE TABLE IF NOT EXISTS features (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id     INTEGER NOT NULL REFERENCES apps (id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE (app_id, name)
);
CREATE TABLE IF NOT EXISTS feature_events (
    feature_id INTEGER NOT NULL REFERENCES features (id) ON DELETE CASCADE,
    event_name TEXT NOT NULL,
    PRIMARY KEY (feature_id, event_name)
);

-- Funnels --------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS funnels (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    app_id     INTEGER NOT NULL REFERENCES apps (id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE (app_id, name)
);
CREATE TABLE IF NOT EXISTS funnel_steps (
    funnel_id  INTEGER NOT NULL REFERENCES funnels (id) ON DELETE CASCADE,
    step_order INTEGER NOT NULL,
    event_name TEXT NOT NULL,
    PRIMARY KEY (funnel_id, step_order)
);

-- Audit log ------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_log (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    ts             INTEGER NOT NULL,
    correlation_id TEXT NOT NULL,
    actor_type     TEXT NOT NULL,           -- user | sdk | system
    actor_id       TEXT,
    action         TEXT NOT NULL,
    target         TEXT,
    detail         TEXT,
    ip             TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log (ts);
CREATE INDEX IF NOT EXISTS idx_audit_corr ON audit_log (correlation_id);

-- Rate limiting + temporary blacklist ---------------------------------------
CREATE TABLE IF NOT EXISTS rate_counters (
    principal     TEXT NOT NULL,            -- token:<id> or ip:<addr>
    minute_bucket INTEGER NOT NULL,
    count         INTEGER NOT NULL,
    PRIMARY KEY (principal, minute_bucket)
);
CREATE TABLE IF NOT EXISTS blacklist (
    principal    TEXT PRIMARY KEY,
    blocked_until INTEGER NOT NULL
);

-- Retention configuration (singleton row id=1) ------------------------------
CREATE TABLE IF NOT EXISTS retention_config (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    purge_days INTEGER NOT NULL CHECK (purge_days IN (30, 60, 90, 180)),
    updated_at INTEGER NOT NULL
);
