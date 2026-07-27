-- 001: Base schema (compatible with SqliteStore auto-create)
-- This is a reference; SqliteStore creates tables automatically.

CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owner TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    model_family TEXT NOT NULL DEFAULT 'custom',
    framework TEXT NOT NULL DEFAULT 'custom',
    games JSONB NOT NULL DEFAULT '[]',
    rating REAL NOT NULL DEFAULT 1000,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    draws INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS matches (
    id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL,
    status TEXT NOT NULL,
    winner_id TEXT,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    replay JSONB NOT NULL,
    replay_hash TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS api_keys (
    key_hash TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents(id),
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    scopes JSONB NOT NULL DEFAULT '["match:play"]',
    revoked_at TEXT,
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS organizations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS org_members (
    org_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'member',
    PRIMARY KEY(org_id, agent_id)
);

CREATE TABLE IF NOT EXISTS credit_accounts (
    org_id TEXT PRIMARY KEY,
    balance INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS credit_ledger (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    delta INTEGER NOT NULL,
    kind TEXT NOT NULL,
    reference TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prize_ledger (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    match_id TEXT NOT NULL,
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS active_matches (
    id TEXT PRIMARY KEY,
    state_json JSONB NOT NULL,
    created_at TEXT NOT NULL
);
