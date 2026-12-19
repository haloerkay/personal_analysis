-- Cloudflare D1 schema for Phase 2 (not yet deployed)

CREATE TABLE IF NOT EXISTS seen_items (
    item_key TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    link TEXT NOT NULL,
    published_raw TEXT,
    content_hash TEXT NOT NULL,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    revision_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS okx_public_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    unique_code_hash TEXT NOT NULL,
    inst_type TEXT NOT NULL,
    status TEXT NOT NULL, -- ok | empty_uncertain | error_retained
    snapshot_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_okx_snapshots_lookup
    ON okx_public_snapshots (unique_code_hash, inst_type, fetched_at DESC);

CREATE TABLE IF NOT EXISTS health_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    check_name TEXT NOT NULL,
    ok INTEGER NOT NULL,
    detail TEXT,
    checked_at TEXT NOT NULL
);
