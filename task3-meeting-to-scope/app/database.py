"""SQLite database connection and schema initialization for Task 3."""

import sqlite3
from pathlib import Path
from typing import Optional
from .config import get_settings


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    client_name TEXT NOT NULL DEFAULT '',
    description TEXT DEFAULT '',
    approved_version INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    meeting_label TEXT NOT NULL, -- e.g. Meeting A, Meeting B, Meeting C
    title TEXT NOT NULL,
    meeting_date TEXT DEFAULT '',
    is_followup INTEGER NOT NULL DEFAULT 0,
    parent_meeting_id TEXT DEFAULT '',
    raw_transcript TEXT NOT NULL,
    chunks_json TEXT DEFAULT '[]',
    processing_status TEXT NOT NULL DEFAULT 'uploaded', -- uploaded | processing | completed | failed
    agent_trace_json TEXT DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS requirements (
    id TEXT PRIMARY KEY, -- stable requirement ID e.g. REQ-001
    project_id TEXT NOT NULL,
    source_meeting_id TEXT NOT NULL,
    description TEXT NOT NULL,
    source_passage TEXT DEFAULT '',
    speaker TEXT DEFAULT '',
    timestamp_ref TEXT DEFAULT '',
    origin_type TEXT NOT NULL DEFAULT 'explicit', -- explicit | ai_inferred
    status TEXT NOT NULL DEFAULT 'proposed', -- proposed | confirmed | modified | removed | out_of_scope
    priority TEXT NOT NULL DEFAULT 'medium', -- high | medium | low
    feasibility_classification TEXT DEFAULT '', -- existing_configuration | existing_feature_with_limitations | potential_custom_development | needs_clarification
    existing_product_solution TEXT DEFAULT '',
    kb_citations_json TEXT DEFAULT '[]',
    acceptance_criteria_json TEXT DEFAULT '[]',
    dependencies_json TEXT DEFAULT '[]',
    estimate_status TEXT NOT NULL DEFAULT 'pending', -- pending | estimated | needs_re_estimate
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scope_versions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    meeting_id TEXT NOT NULL,
    version_number INTEGER NOT NULL,
    scope_json TEXT NOT NULL,
    estimates_json TEXT NOT NULL,
    proposal_json TEXT NOT NULL,
    change_report_json TEXT DEFAULT '{}',
    approval_status TEXT NOT NULL DEFAULT 'pending_approval', -- pending_approval | approved | rejected
    reviewer_name TEXT DEFAULT '',
    reviewer_notes TEXT DEFAULT '',
    approved_at TEXT DEFAULT '',
    ai_mode TEXT NOT NULL DEFAULT 'mock',
    model_used TEXT DEFAULT '',
    prompt_version TEXT DEFAULT 'v1.0.0',
    created_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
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
    path = Path(db_path) if db_path else settings.resolve_path(settings.task3_db_path)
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
