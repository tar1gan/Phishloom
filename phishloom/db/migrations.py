from __future__ import annotations

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaigns (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    scenario_type       TEXT NOT NULL,
    pretext             TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'draft',
    config              TEXT NOT NULL DEFAULT '{}',
    gophish_campaign_id INTEGER,
    created_at          TEXT NOT NULL,
    armed_at            TEXT,
    launched_at         TEXT,
    closed_at           TEXT
);

CREATE TABLE IF NOT EXISTS targets (
    id          TEXT PRIMARY KEY,
    email       TEXT NOT NULL,
    first_name  TEXT,
    last_name   TEXT,
    position    TEXT,
    department  TEXT,
    segment     TEXT,
    tags        TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS campaign_targets (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    target_id   TEXT NOT NULL REFERENCES targets(id),
    status      TEXT NOT NULL DEFAULT 'pending',
    PRIMARY KEY (campaign_id, target_id)
);

CREATE TABLE IF NOT EXISTS tokens (
    token       TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    target_id   TEXT NOT NULL REFERENCES targets(id),
    channel     TEXT NOT NULL,
    payload_url TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id          TEXT PRIMARY KEY,
    token       TEXT NOT NULL REFERENCES tokens(token),
    campaign_id TEXT NOT NULL,
    target_id   TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    channel     TEXT NOT NULL,
    timestamp   TEXT NOT NULL,
    source_ip   TEXT,
    user_agent  TEXT,
    metadata    TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS submissions (
    id                  TEXT PRIMARY KEY,
    token               TEXT NOT NULL REFERENCES tokens(token),
    campaign_id         TEXT NOT NULL,
    target_id           TEXT NOT NULL,
    username            TEXT,
    password            TEXT,
    otp                 TEXT,
    form_fields         TEXT NOT NULL DEFAULT '{}',
    browser_fingerprint TEXT NOT NULL DEFAULT '{}',
    geo                 TEXT NOT NULL DEFAULT '{}',
    time_on_page        INTEGER,
    source_ip           TEXT,
    user_agent          TEXT,
    referrer            TEXT,
    timestamp           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stages (
    id              TEXT PRIMARY KEY,
    campaign_id     TEXT NOT NULL REFERENCES campaigns(id),
    stage_number    INTEGER NOT NULL,
    scenario_type   TEXT NOT NULL,
    config          TEXT NOT NULL DEFAULT '{}',
    trigger_event   TEXT,
    UNIQUE (campaign_id, stage_number)
);

CREATE TABLE IF NOT EXISTS target_stage (
    campaign_id     TEXT NOT NULL,
    target_id       TEXT NOT NULL,
    current_stage   INTEGER NOT NULL DEFAULT 1,
    updated_at      TEXT NOT NULL,
    PRIMARY KEY (campaign_id, target_id)
);

CREATE TABLE IF NOT EXISTS pretext_templates (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    category    TEXT NOT NULL,
    subject     TEXT NOT NULL,
    html_body   TEXT NOT NULL,
    text_body   TEXT,
    landing_type TEXT,
    tags        TEXT NOT NULL DEFAULT '[]',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evilginx_sessions (
    id          TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    target_id   TEXT,
    phishlet    TEXT NOT NULL,
    username    TEXT,
    tokens      TEXT NOT NULL DEFAULT '{}',
    cookies     TEXT NOT NULL DEFAULT '{}',
    user_agent  TEXT,
    source_ip   TEXT,
    captured_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_campaign ON events(campaign_id);
CREATE INDEX IF NOT EXISTS idx_events_target ON events(target_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
CREATE INDEX IF NOT EXISTS idx_tokens_campaign ON tokens(campaign_id);
CREATE INDEX IF NOT EXISTS idx_submissions_campaign ON submissions(campaign_id);
"""


# Idempotent column additions for databases created before a column existed.
# SQLite's CREATE TABLE IF NOT EXISTS never alters an existing table, so new
# columns must be backfilled explicitly.
_COLUMN_ADDITIONS: dict[str, dict[str, str]] = {
    "submissions": {
        "source_ip": "TEXT",
        "user_agent": "TEXT",
        "referrer": "TEXT",
    },
}


async def _ensure_columns(db: aiosqlite.Connection) -> None:
    for table, columns in _COLUMN_ADDITIONS.items():
        async with db.execute(f"PRAGMA table_info({table})") as cur:
            existing = {row[1] for row in await cur.fetchall()}
        for col, ddl in columns.items():
            if col not in existing:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


async def run_migrations(db: aiosqlite.Connection) -> None:
    await db.executescript(SCHEMA)
    await _ensure_columns(db)
    await db.commit()
