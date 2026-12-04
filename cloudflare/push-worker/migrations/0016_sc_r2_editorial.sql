CREATE TABLE IF NOT EXISTS sc_r2_editorial_preferences (
 subscription_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN(0,1)), updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sc_r2_editorial_articles (
 id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, factual_revision TEXT NOT NULL, discovered_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sc_r2_editorial_deliveries (
 article_id TEXT NOT NULL, installation_id TEXT NOT NULL, subscription_id TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN('claimed','accepted','rejected','uncertain','revoked')), updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(article_id,installation_id)
);
CREATE INDEX IF NOT EXISTS idx_sc_r2_editorial_optin ON sc_r2_editorial_preferences(enabled,updated_at);
