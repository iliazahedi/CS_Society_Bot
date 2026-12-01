/**
 * CS Society Bot — Cloudflare Workers
 * D1 schema (identical to schema.sql — keep both in sync).
 * Applied by the /__setup endpoint or `wrangler d1 execute`.
 */

export const SCHEMA_SQL = `
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    formatted_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    reviewer_id INTEGER,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    published_at TEXT,
    channel_message_id INTEGER,
    media_file_id TEXT,
    media_type TEXT,
    content_hash TEXT,
    source_id TEXT,
    source_name TEXT,
    source_url TEXT,
    source_published_at TEXT,
    event_data TEXT,
    quality_score INTEGER,
    quality_status TEXT,
    quality_report TEXT,
    duplicate_of INTEGER
);

CREATE INDEX IF NOT EXISTS idx_drafts_status ON drafts(status);
CREATE INDEX IF NOT EXISTS idx_drafts_content_hash ON drafts(content_hash);
CREATE INDEX IF NOT EXISTS idx_drafts_quality ON drafts(quality_status);
CREATE INDEX IF NOT EXISTS idx_drafts_source_url ON drafts(source_url);

CREATE TABLE IF NOT EXISTS source_registry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL,
    category TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'fa',
    enabled INTEGER NOT NULL DEFAULT 1,
    is_builtin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_source_registry_enabled ON source_registry(enabled);

CREATE TABLE IF NOT EXISTS user_state (
    user_id INTEGER PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

INSERT OR IGNORE INTO source_registry
    (source_key, name, url, source_type, category, language, enabled, is_builtin, created_at)
VALUES
    ('zoomit', 'زومیت', 'https://www.zoomit.ir/feed/', 'rss', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00'),
    ('digiato', 'دیجیاتو', 'https://digiato.com/feed/', 'rss', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00'),
    ('digiato_ai', 'دیجیاتو - هوش مصنوعی', 'https://digiato.com/topic/tech/artificial-intelligence/feed', 'rss', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00'),
    ('gadgetnews', 'گجت نیوز', 'https://gadgetnews.net/feed/', 'rss', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00'),
    ('sharif_prm', 'دانشگاه صنعتی شریف', 'https://t.me/s/sharif_prm', 'telegram', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00'),
    ('iust_official', 'دانشگاه علم و صنعت ایران', 'https://t.me/s/iust_official', 'telegram', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00'),
    ('fumpr', 'دانشگاه فردوسی مشهد', 'https://t.me/s/fumpr', 'telegram', 'news', 'fa', 1, 1, '2026-01-01T00:00:00+00:00');
`;
