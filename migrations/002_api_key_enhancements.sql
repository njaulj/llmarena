-- 002: API key enhancements — scopes, revocation, rate limits

-- Add scope and lifecycle columns to api_keys (safe on both SQLite and PostgreSQL)
-- SQLite doesn't support ADD COLUMN IF NOT EXISTS, so this is for PostgreSQL reference

ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS scopes JSONB NOT NULL DEFAULT '["match:play"]';
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS revoked_at TEXT;
ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS expires_at TEXT;

CREATE TABLE IF NOT EXISTS rate_limits (
    agent_id TEXT NOT NULL,
    window_start TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(agent_id, window_start)
);
