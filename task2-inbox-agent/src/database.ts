import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import type { DatabaseSync as DatabaseSyncType } from "node:sqlite";
import { getConfig } from "./config.js";

const require = createRequire(import.meta.url);
const { DatabaseSync } = require("node:sqlite") as typeof import("node:sqlite");

const SCHEMA_SQL = `
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS emails (
  id TEXT PRIMARY KEY,
  customer_name TEXT NOT NULL,
  customer_email TEXT DEFAULT '',
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  dataset_category TEXT DEFAULT '',
  expected_classification TEXT DEFAULT '',
  important_facts_json TEXT DEFAULT '[]',
  expected_risk_level TEXT DEFAULT '',
  expected_action TEXT DEFAULT '',
  knowledge_reference TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending', -- pending | drafted | approved_sent | rejected | escalated
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS email_drafts (
  id TEXT PRIMARY KEY,
  email_id TEXT NOT NULL,
  predicted_category TEXT NOT NULL,
  customer_intent TEXT NOT NULL,
  urgency TEXT NOT NULL,
  risk_level TEXT NOT NULL,
  important_entities_json TEXT DEFAULT '[]',
  requires_product_knowledge INTEGER NOT NULL DEFAULT 1,
  mandatory_human_approval INTEGER NOT NULL DEFAULT 1,
  customer_request_summary TEXT NOT NULL,
  suggested_response TEXT NOT NULL,
  retrieved_sources_json TEXT DEFAULT '[]',
  kb_status TEXT NOT NULL DEFAULT 'not_queried',
  suggested_next_action TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  model_version TEXT NOT NULL,
  ai_mode TEXT NOT NULL,
  validation_passed INTEGER NOT NULL DEFAULT 1,
  validation_errors_json TEXT DEFAULT '[]',
  created_at TEXT NOT NULL,
  FOREIGN KEY (email_id) REFERENCES emails(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS feedback_history (
  id TEXT PRIMARY KEY,
  email_id TEXT NOT NULL,
  draft_id TEXT NOT NULL,
  predicted_category TEXT NOT NULL,
  retrieved_sources_json TEXT DEFAULT '[]',
  generated_draft TEXT NOT NULL,
  human_edited_response TEXT DEFAULT '',
  final_sent_response TEXT DEFAULT '',
  was_edited INTEGER NOT NULL DEFAULT 0,
  prompt_version TEXT NOT NULL,
  model_version TEXT NOT NULL,
  approval_outcome TEXT NOT NULL, -- approved_unchanged | edited_and_sent | rejected | escalated
  correction_reason TEXT DEFAULT '',
  reviewer_name TEXT DEFAULT 'Consultant',
  sending_mode TEXT NOT NULL DEFAULT 'simulated',
  created_at TEXT NOT NULL,
  FOREIGN KEY (email_id) REFERENCES emails(id) ON DELETE CASCADE,
  FOREIGN KEY (draft_id) REFERENCES email_drafts(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS category_approval_state (
  category TEXT PRIMARY KEY,
  consecutive_unchanged_approvals INTEGER NOT NULL DEFAULT 0,
  total_approvals INTEGER NOT NULL DEFAULT 0,
  total_edits_or_rejects INTEGER NOT NULL DEFAULT 0,
  eligible_for_trial INTEGER NOT NULL DEFAULT 0,
  autonomous_enabled INTEGER NOT NULL DEFAULT 0,
  safety_locked INTEGER NOT NULL DEFAULT 0, -- 1 for high-risk financial/complaint categories
  last_event TEXT DEFAULT '',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approval_streak_log (
  id TEXT PRIMARY KEY,
  category TEXT NOT NULL,
  email_id TEXT NOT NULL,
  draft_id TEXT NOT NULL,
  event_type TEXT NOT NULL, -- increment | reset | autonomous_enabled | autonomous_disabled
  previous_count INTEGER NOT NULL,
  new_count INTEGER NOT NULL,
  reason TEXT DEFAULT '',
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
`;

export function openDatabase(customPath?: string): DatabaseSyncType {
  const dbPath = customPath ?? getConfig().dbPath;
  fs.mkdirSync(path.dirname(dbPath), { recursive: true });
  const db = new DatabaseSync(dbPath);
  db.exec(SCHEMA_SQL);
  return db;
}
