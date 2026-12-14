import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { DatabaseSync } from "node:sqlite";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DATASET_PATH = path.resolve(__dirname, "../../../sample-data/emails-dataset.json");

export interface SeedEmailRecord {
  id: string;
  customer_name: string;
  customer_email?: string;
  subject: string;
  body: string;
  category: string;
  expected_classification: string;
  important_facts: string[];
  risk_level: string;
  expected_action: string;
  knowledge_reference: string;
}

export function seedEmailsDataset(db: DatabaseSync, customJsonPath?: string): number {
  const filePath = customJsonPath ?? DATASET_PATH;
  if (!fs.existsSync(filePath)) {
    return 0;
  }
  const items = JSON.parse(fs.readFileSync(filePath, "utf-8")) as SeedEmailRecord[];
  const nowIso = new Date().toISOString();

  const stmt = db.prepare(`
    INSERT OR IGNORE INTO emails
    (id, customer_name, customer_email, subject, body, dataset_category, expected_classification,
     important_facts_json, expected_risk_level, expected_action, knowledge_reference, status, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
  `);

  let inserted = 0;
  for (const item of items) {
    const info = stmt.run(
      item.id,
      item.customer_name,
      item.customer_email ?? "",
      item.subject,
      item.body,
      item.category,
      item.expected_classification,
      JSON.stringify(item.important_facts ?? []),
      item.risk_level,
      item.expected_action,
      item.knowledge_reference,
      nowIso
    );
    inserted += Number(info.changes ?? 0);
  }
  return inserted;
}
