import crypto from "node:crypto";
import express from "express";
import cors from "cors";
import { getConfig } from "./config.js";
import { openDatabase } from "./database.js";
import { generateEmailDraft } from "./drafting/generator.js";
import { seedEmailsDataset } from "./email/dataset.js";
import { EmailCategoryEnum, IncomingEmailSchema } from "./email/schemas.js";
import { runTask2Evaluation } from "./evaluation/runner.js";
import {
  analyzeFeedbackPatterns,
  applyHumanReviewDecision,
  initializeCategoryStates,
  ReviewAction,
  setAutonomousTrialMode,
} from "./feedback/approvalTracker.js";
import { KnowledgeBrainClient, KnowledgeLookupResult } from "./knowledge-client/client.js";

export function createApp(
  customDbPath?: string,
  customKbLookup?: (q: string) => Promise<KnowledgeLookupResult>
) {
  const config = getConfig();
  const db = openDatabase(customDbPath);
  seedEmailsDataset(db);
  initializeCategoryStates(db);

  const kbClient = new KnowledgeBrainClient(config.knowledgeBrainUrl, config.knowledgeBrainTimeoutMs);
  const kbLookup = customKbLookup ?? ((q: string) => kbClient.query(q));

  const app = express();
  app.use(cors({ origin: config.corsOrigins, credentials: true }));
  app.use(express.json({ limit: "2mb" }));

  app.get("/health", (_req, res) => {
    const emailCount = (db.prepare("SELECT COUNT(*) AS cnt FROM emails").get() as { cnt: number }).cnt;
    const pendingCount = (
      db.prepare("SELECT COUNT(*) AS cnt FROM emails WHERE status IN ('pending', 'drafted')").get() as {
        cnt: number;
      }
    ).cnt;
    const feedbackCount = (
      db.prepare("SELECT COUNT(*) AS cnt FROM feedback_history").get() as { cnt: number }
    ).cnt;

    res.json({
      status: "ok",
      service: "task2-inbox-agent",
      ai_mode: config.aiMode,
      model_primary: config.claudeModelPrimary,
      knowledge_brain_url: config.knowledgeBrainUrl,
      email_sending_mode: config.emailSendingMode,
      emails_total: emailCount,
      pending_approvals: pendingCount,
      feedback_records: feedbackCount,
    });
  });

  app.get("/emails", (req, res) => {
    const category = typeof req.query.category === "string" ? req.query.category : "";
    const status = typeof req.query.status === "string" ? req.query.status : "";
    let sql = "SELECT * FROM emails WHERE 1=1";
    const params: string[] = [];
    if (category) {
      sql += " AND dataset_category = ?";
      params.push(category);
    }
    if (status) {
      sql += " AND status = ?";
      params.push(status);
    }
    sql += " ORDER BY id ASC";
    const rows = db.prepare(sql).all(...params) as Array<Record<string, unknown>>;

    // Attach latest draft per email
    const draftStmt = db.prepare(
      "SELECT * FROM email_drafts WHERE email_id = ? ORDER BY created_at DESC LIMIT 1"
    );
    const enriched = rows.map((row) => {
      const latestDraft = draftStmt.get(String(row.id)) as Record<string, unknown> | undefined;
      return {
        ...row,
        important_facts: JSON.parse(String(row.important_facts_json ?? "[]")),
        latest_draft: latestDraft
          ? {
              ...latestDraft,
              important_entities: JSON.parse(String(latestDraft.important_entities_json ?? "[]")),
              retrieved_sources: JSON.parse(String(latestDraft.retrieved_sources_json ?? "[]")),
              validation_errors: JSON.parse(String(latestDraft.validation_errors_json ?? "[]")),
              requires_product_knowledge: Boolean(latestDraft.requires_product_knowledge),
              mandatory_human_approval: Boolean(latestDraft.mandatory_human_approval),
              validation_passed: Boolean(latestDraft.validation_passed),
            }
          : null,
      };
    });

    res.json({ emails: enriched, total: enriched.length });
  });

  app.post("/emails", (req, res) => {
    const parsed = IncomingEmailSchema.safeParse(req.body);
    if (!parsed.success) {
      res.status(400).json({ error: "Invalid email payload", details: parsed.error.flatten() });
      return;
    }
    const id = parsed.data.id ?? `EM-${crypto.randomUUID().slice(0, 6).toUpperCase()}`;
    const nowIso = new Date().toISOString();
    db.prepare(`
      INSERT INTO emails
      (id, customer_name, customer_email, subject, body, dataset_category, status, created_at)
      VALUES (?, ?, ?, ?, ?, 'custom', 'pending', ?)
    `).run(
      id,
      parsed.data.customer_name,
      parsed.data.customer_email ?? "",
      parsed.data.subject,
      parsed.data.body,
      nowIso
    );
    res.status(201).json({ id, status: "pending" });
  });

  app.post("/emails/:id/process", async (req, res) => {
    const email = db.prepare("SELECT * FROM emails WHERE id = ?").get(req.params.id) as
      | Record<string, unknown>
      | undefined;
    if (!email) {
      res.status(404).json({ error: `Email '${req.params.id}' not found` });
      return;
    }

    try {
      const out = await generateEmailDraft({
        customerName: String(email.customer_name),
        subject: String(email.subject),
        body: String(email.body),
        kbLookup,
      });

      const draftId = `drf_${crypto.randomUUID().slice(0, 12)}`;
      const nowIso = new Date().toISOString();
      db.prepare(`
        INSERT INTO email_drafts
        (id, email_id, predicted_category, customer_intent, urgency, risk_level,
         important_entities_json, requires_product_knowledge, mandatory_human_approval,
         customer_request_summary, suggested_response, retrieved_sources_json, kb_status,
         suggested_next_action, prompt_version, model_version, ai_mode, validation_passed,
         validation_errors_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        draftId,
        String(email.id),
        out.classification.email_category,
        out.classification.customer_intent,
        out.classification.urgency,
        out.classification.risk_level,
        JSON.stringify(out.classification.important_entities),
        out.classification.requires_product_knowledge ? 1 : 0,
        out.classification.mandatory_human_approval ? 1 : 0,
        out.draft.customer_request_summary,
        out.draft.suggested_response,
        JSON.stringify(out.draft.retrieved_source_references),
        out.kbStatus,
        out.draft.suggested_next_action,
        config.promptVersion,
        out.modelUsed,
        out.aiMode,
        out.validationPassed ? 1 : 0,
        JSON.stringify(out.validationErrors),
        nowIso
      );

      if (email.status === "pending") {
        db.prepare("UPDATE emails SET status = 'drafted' WHERE id = ?").run(String(email.id));
      }

      res.json({
        draft_id: draftId,
        email_id: email.id,
        classification: out.classification,
        draft: out.draft,
        kb_status: out.kbStatus,
        validation_passed: out.validationPassed,
        validation_errors: out.validationErrors,
        ai_mode: out.aiMode,
        model_used: out.modelUsed,
        prompt_version: config.promptVersion,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      res.status(500).json({ error: `Failed processing email: ${msg}` });
    }
  });

  app.post("/emails/:id/review", (req, res) => {
    const { draft_id, action, edited_response, correction_reason, reviewer_name } = req.body ?? {};
    if (!draft_id || !["approve_send", "edit_send", "reject", "escalate"].includes(action)) {
      res.status(400).json({ error: "Invalid review request (draft_id and valid action required)" });
      return;
    }

    try {
      const result = applyHumanReviewDecision(db, {
        emailId: req.params.id,
        draftId: String(draft_id),
        action: action as ReviewAction,
        editedResponse: edited_response,
        correctionReason: correction_reason,
        reviewerName: reviewer_name,
      });
      res.json(result);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      const status = msg.includes("not found") ? 404 : 400;
      res.status(status).json({ error: msg });
    }
  });

  app.get("/feedback", (_req, res) => {
    res.json(analyzeFeedbackPatterns(db));
  });

  app.get("/approvals/status", (_req, res) => {
    const states = db
      .prepare("SELECT * FROM category_approval_state ORDER BY category ASC")
      .all() as Array<Record<string, unknown>>;
    const logs = db
      .prepare("SELECT * FROM approval_streak_log ORDER BY created_at DESC LIMIT 50")
      .all();

    res.json({
      threshold: config.autonomousApprovalThreshold,
      categories: states.map((s) => ({
        ...s,
        eligible_for_trial: Boolean(s.eligible_for_trial),
        autonomous_enabled: Boolean(s.autonomous_enabled),
        safety_locked: Boolean(s.safety_locked),
      })),
      streak_logs: logs,
    });
  });

  app.post("/approvals/:category/autonomous", (req, res) => {
    const parsedCat = EmailCategoryEnum.safeParse(req.params.category);
    if (!parsedCat.success) {
      res.status(400).json({ error: `Invalid category '${req.params.category}'` });
      return;
    }
    const enabled = Boolean(req.body?.enabled);
    try {
      const result = setAutonomousTrialMode(db, parsedCat.data, enabled);
      res.json(result);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      res.status(400).json({ error: msg });
    }
  });

  app.post("/evaluation/run", async (_req, res) => {
    const summary = await runTask2Evaluation(db, kbLookup);
    res.json(summary);
  });

  app.get("/evaluation/results", (_req, res) => {
    const runs = (
      db.prepare("SELECT * FROM eval_runs ORDER BY executed_at DESC, test_id ASC LIMIT 200").all() as Array<
        Record<string, unknown>
      >
    ).map((r) => ({
      ...r,
      metrics: JSON.parse(String(r.metrics_json ?? "{}")),
      passed: Boolean(r.passed),
    }));
    res.json({
      service: "task2-inbox-agent",
      executed_count: runs.length,
      runs,
    });
  });

  return { app, db, config };
}

const isMain =
  (process.argv[1] && process.argv[1].endsWith("index.ts")) ||
  process.argv[1]?.endsWith("index.js");
if (isMain) {
  const { app, config } = createApp();
  app.listen(config.port, () => {
    console.log(
      `[task2-inbox-agent] Listening on http://localhost:${config.port} (ai_mode=${config.aiMode}, sending=${config.emailSendingMode})`
    );
  });
}
