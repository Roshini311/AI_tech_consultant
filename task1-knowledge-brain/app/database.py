"""SQLite database connection and schema initialization for Task 1."""

import sqlite3
from pathlib import Path
from typing import Optional
from .config import get_settings


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    url TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    section_category TEXT DEFAULT '',
    last_modified TEXT DEFAULT '',
    content_hash TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active', -- active | removed | failed
    normalized_json_path TEXT DEFAULT '',
    plain_text TEXT DEFAULT '',
    word_count INTEGER DEFAULT 0,
    image_count INTEGER DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    first_ingested_at TEXT NOT NULL,
    last_ingested_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS article_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    title TEXT NOT NULL,
    plain_text TEXT NOT NULL,
    normalized_json_path TEXT DEFAULT '',
    captured_at TEXT NOT NULL,
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS article_images (
    id TEXT PRIMARY KEY,
    article_id TEXT NOT NULL,
    image_url TEXT NOT NULL,
    local_path TEXT DEFAULT '',
    alt_text TEXT DEFAULT '',
    nearby_text TEXT DEFAULT '',
    section_heading TEXT DEFAULT '',
    vision_description TEXT DEFAULT '',
    extracted_ui_labels TEXT DEFAULT '[]',
    uncertainty_note TEXT DEFAULT '',
    vision_model TEXT DEFAULT '',
    ai_mode TEXT DEFAULT 'mock',
    processed_at TEXT DEFAULT '',
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    article_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    section_heading TEXT DEFAULT '',
    content TEXT NOT NULL,
    token_estimate INTEGER DEFAULT 0,
    image_ids_json TEXT DEFAULT '[]',
    metadata_json TEXT DEFAULT '{}',
    embedding_json TEXT DEFAULT '[]',
    embedding_dim INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    FOREIGN KEY (article_id) REFERENCES articles(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id TEXT PRIMARY KEY,
    trigger_type TEXT NOT NULL DEFAULT 'manual', -- manual | scheduled | resume
    status TEXT NOT NULL DEFAULT 'running', -- running | completed | failed | partial
    limit_count INTEGER DEFAULT 0,
    total_urls INTEGER DEFAULT 0,
    new_count INTEGER DEFAULT 0,
    updated_count INTEGER DEFAULT 0,
    unchanged_count INTEGER DEFAULT 0,
    removed_count INTEGER DEFAULT 0,
    failed_count INTEGER DEFAULT 0,
    processed_count INTEGER DEFAULT 0,
    started_at TEXT NOT NULL,
    finished_at TEXT DEFAULT '',
    error_summary TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS ingestion_manifest_items (
    url TEXT PRIMARY KEY,
    last_run_id TEXT NOT NULL,
    sitemap_lastmod TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending', -- pending | done | failed | removed | skipped
    retry_count INTEGER DEFAULT 0,
    last_error TEXT DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS query_logs (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    answer_status TEXT NOT NULL,
    confidence REAL,
    human_assistance_required INTEGER NOT NULL DEFAULT 0,
    citations_json TEXT DEFAULT '[]',
    image_refs_json TEXT DEFAULT '[]',
    model_used TEXT DEFAULT '',
    ai_mode TEXT DEFAULT 'mock',
    latency_ms INTEGER DEFAULT 0,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS escalations (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    context TEXT DEFAULT '',
    retrieved_evidence_json TEXT DEFAULT '[]',
    escalation_reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open', -- open | resolved | dismissed
    created_at TEXT NOT NULL,
    resolved_at TEXT DEFAULT '',
    reviewer_name TEXT DEFAULT '',
    approved_answer TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS expert_knowledge (
    id TEXT PRIMARY KEY,
    escalation_id TEXT NOT NULL,
    question TEXT NOT NULL,
    approved_answer TEXT NOT NULL,
    scope_note TEXT DEFAULT 'Applies to specific escalated question; verify before generalizing.',
    reviewer_name TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY (escalation_id) REFERENCES escalations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS eval_dataset_items (
    id TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    expected_behavior TEXT NOT NULL,
    expected_keywords_json TEXT DEFAULT '[]',
    should_abstain INTEGER NOT NULL DEFAULT 0,
    requires_image INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'seed', -- seed | escalation
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS eval_runs (
    id TEXT PRIMARY KEY,
    test_id TEXT NOT NULL,
    input_text TEXT NOT NULL,
    expected_output TEXT NOT NULL,
    actual_output TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    ai_mode TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    quality_score REAL NOT NULL,
    latency_ms INTEGER NOT NULL,
    estimated_cost_usd REAL NOT NULL,
    passed INTEGER NOT NULL,
    failure_reason TEXT DEFAULT '',
    executed_at TEXT NOT NULL
);
"""


def get_db_path(db_path: Optional[str] = None) -> Path:
    settings = get_settings()
    path = Path(db_path) if db_path else settings.resolve_path(settings.task1_db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = get_db_path(db_path)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[str] = None) -> None:
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()
