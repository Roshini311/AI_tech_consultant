import crypto from "node:crypto";
import type { DatabaseSync } from "node:sqlite";
import { getConfig } from "../config.js";
import { EmailCategory, EmailCategoryEnum, HIGH_RISK_CATEGORIES } from "../email/schemas.js";

export type ReviewAction = "approve_send" | "edit_send" | "reject" | "escalate";

export function initializeCategoryStates(db: DatabaseSync): void {
  const nowIso = new Date().toISOString();
  const stmt = db.prepare(`
    INSERT OR IGNORE INTO category_approval_state
    (category, consecutive_unchanged_approvals, total_approvals, total_edits_or_rejects,
     eligible_for_trial, autonomous_enabled, safety_locked, last_event, updated_at)
    VALUES (?, 0, 0, 0, 0, 0, ?, 'initialized', ?)
  `);
  for (const cat of EmailCategoryEnum.options) {
    stmt.run(cat, HIGH_RISK_CATEGORIES.has(cat) ? 1 : 0, nowIso);
  }
}

export interface ReviewDecisionInput {
  emailId: string;
  draftId: string;
  action: ReviewAction;
  editedResponse?: string;
  correctionReason?: string;
  reviewerName?: string;
}

export function applyHumanReviewDecision(db: DatabaseSync, input: ReviewDecisionInput) {
  initializeCategoryStates(db);
  const config = getConfig();
  const nowIso = new Date().toISOString();

  const email = db.prepare("SELECT * FROM emails WHERE id = ?").get(input.emailId) as
    | Record<string, unknown>
    | undefined;
  if (!email) {
    throw new Error(`Email '${input.emailId}' not found`);
  }
  if (email.status === "approved_sent" && (input.action === "approve_send" || input.action === "edit_send")) {
    throw new Error(`Duplicate send blocked: email '${input.emailId}' was already sent in simulated mode.`);
  }

  const draft = db.prepare("SELECT * FROM email_drafts WHERE id = ? AND email_id = ?").get(
    input.draftId,
    input.emailId
  ) as Record<string, unknown> | undefined;
  if (!draft) {
    throw new Error(`Draft '${input.draftId}' for email '${input.emailId}' not found`);
  }

  const category = String(draft.predicted_category) as EmailCategory;
  const generatedDraft = String(draft.suggested_response);
  const validationPassed = Number(draft.validation_passed) === 1;

  let finalSentResponse = "";
  let humanEditedResponse = "";
  let wasEdited = false;
  let approvalOutcome: "approved_unchanged" | "edited_and_sent" | "rejected" | "escalated";
  let newEmailStatus: string;

  if (input.action === "approve_send") {
    finalSentResponse = generatedDraft;
    approvalOutcome = "approved_unchanged";
    newEmailStatus = "approved_sent";
  } else if (input.action === "edit_send") {
    const edited = (input.editedResponse ?? "").trim();
    if (!edited) {
      throw new Error("editedResponse is required for edit_send action");
    }
    humanEditedResponse = edited;
    finalSentResponse = edited;
    wasEdited = edited !== generatedDraft.trim();
    approvalOutcome = wasEdited ? "edited_and_sent" : "approved_unchanged";
    newEmailStatus = "approved_sent";
  } else if (input.action === "reject") {
    approvalOutcome = "rejected";
    newEmailStatus = "rejected";
  } else {
    approvalOutcome = "escalated";
    newEmailStatus = "escalated";
  }

  const feedbackId = `fb_${crypto.randomUUID().slice(0, 12)}`;
  db.prepare(`
    INSERT INTO feedback_history
    (id, email_id, draft_id, predicted_category, retrieved_sources_json, generated_draft,
     human_edited_response, final_sent_response, was_edited, prompt_version, model_version,
     approval_outcome, correction_reason, reviewer_name, sending_mode, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    feedbackId,
    input.emailId,
    input.draftId,
    category,
    String(draft.retrieved_sources_json ?? "[]"),
    generatedDraft,
    humanEditedResponse,
    finalSentResponse,
    wasEdited ? 1 : 0,
    String(draft.prompt_version),
    String(draft.model_version),
    approvalOutcome,
    input.correctionReason ?? "",
    input.reviewerName ?? "Consultant",
    config.emailSendingMode,
    nowIso
  );

  db.prepare("UPDATE emails SET status = ? WHERE id = ?").run(newEmailStatus, input.emailId);

  // Update 20-consecutive-approval streak rule
  const state = db
    .prepare("SELECT * FROM category_approval_state WHERE category = ?")
    .get(category) as Record<string, unknown>;
  const prevCount = Number(state.consecutive_unchanged_approvals);
  const safetyLocked = Number(state.safety_locked) === 1 || HIGH_RISK_CATEGORIES.has(category);
  const qualifiesForStreak = approvalOutcome === "approved_unchanged" && validationPassed;

  let newCount = prevCount;
  let totalApprovals = Number(state.total_approvals);
  let totalEditsRejects = Number(state.total_edits_or_rejects);
  let eventType: "increment" | "reset" = "increment";
  let streakReason = "Unchanged draft approved and sent (simulated)";

  if (qualifiesForStreak) {
    newCount = prevCount + 1;
    totalApprovals += 1;
    eventType = "increment";
  } else {
    newCount = 0;
    totalEditsRejects += 1;
    eventType = "reset";
    streakReason =
      !validationPassed
        ? "Reset: draft failed safety/schema validation"
        : `Reset due to ${approvalOutcome}${input.correctionReason ? `: ${input.correctionReason}` : ""}`;
  }

  const eligibleForTrial = !safetyLocked && newCount >= config.autonomousApprovalThreshold ? 1 : 0;
  const autonomousEnabled = eligibleForTrial === 1 ? Number(state.autonomous_enabled) : 0;

  db.prepare(`
    UPDATE category_approval_state
    SET consecutive_unchanged_approvals = ?,
        total_approvals = ?,
        total_edits_or_rejects = ?,
        eligible_for_trial = ?,
        autonomous_enabled = ?,
        safety_locked = ?,
        last_event = ?,
        updated_at = ?
    WHERE category = ?
  `).run(
    newCount,
    totalApprovals,
    totalEditsRejects,
    eligibleForTrial,
    autonomousEnabled,
    safetyLocked ? 1 : 0,
    streakReason,
    nowIso,
    category
  );

  db.prepare(`
    INSERT INTO approval_streak_log
    (id, category, email_id, draft_id, event_type, previous_count, new_count, reason, created_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
  `).run(
    `stk_${crypto.randomUUID().slice(0, 12)}`,
    category,
    input.emailId,
    input.draftId,
    eventType,
    prevCount,
    newCount,
    streakReason,
    nowIso
  );

  return {
    feedback_id: feedbackId,
    email_id: input.emailId,
    status: newEmailStatus,
    approval_outcome: approvalOutcome,
    sending_mode: config.emailSendingMode,
    simulated_delivery_notice:
      newEmailStatus === "approved_sent"
        ? "Simulated email dispatch recorded (not sent via external SMTP)."
        : "",
    category,
    streak: {
      previous_count: prevCount,
      new_count: newCount,
      threshold: config.autonomousApprovalThreshold,
      eligible_for_trial: Boolean(eligibleForTrial),
      autonomous_enabled: Boolean(autonomousEnabled),
      safety_locked: safetyLocked,
    },
  };
}

export function setAutonomousTrialMode(
  db: DatabaseSync,
  category: EmailCategory,
  enabled: boolean
) {
  initializeCategoryStates(db);
  const nowIso = new Date().toISOString();
  const state = db
    .prepare("SELECT * FROM category_approval_state WHERE category = ?")
    .get(category) as Record<string, unknown> | undefined;

  if (!state) {
    throw new Error(`Unknown category '${category}'`);
  }

  const safetyLocked = Number(state.safety_locked) === 1 || HIGH_RISK_CATEGORIES.has(category);
  const currentCount = Number(state.consecutive_unchanged_approvals);

  if (!enabled) {
    // Immediate disable mechanism always allowed
    db.prepare(
      "UPDATE category_approval_state SET autonomous_enabled = 0, last_event = 'Manually disabled', updated_at = ? WHERE category = ?"
    ).run(nowIso, category);
    db.prepare(`
      INSERT INTO approval_streak_log
      (id, category, email_id, draft_id, event_type, previous_count, new_count, reason, created_at)
      VALUES (?, ?, '', '', 'autonomous_disabled', ?, ?, 'Immediate disable triggered by operator', ?)
    `).run(`stk_${crypto.randomUUID().slice(0, 12)}`, category, currentCount, currentCount, nowIso);
    return { category, autonomous_enabled: false };
  }

  if (safetyLocked) {
    throw new Error(
      `Category '${category}' is safety-locked (financial/high-risk) and cannot enable autonomous sending.`
    );
  }
  if (Number(state.eligible_for_trial) !== 1) {
    throw new Error(
      `Category '${category}' has ${currentCount}/${getConfig().autonomousApprovalThreshold} consecutive unchanged approvals and is not yet eligible.`
    );
  }

  db.prepare(
    "UPDATE category_approval_state SET autonomous_enabled = 1, last_event = 'Autonomous trial explicitly enabled', updated_at = ? WHERE category = ?"
  ).run(nowIso, category);
  db.prepare(`
    INSERT INTO approval_streak_log
    (id, category, email_id, draft_id, event_type, previous_count, new_count, reason, created_at)
    VALUES (?, ?, '', '', 'autonomous_enabled', ?, ?, 'Explicit operator configuration enabled autonomous trial', ?)
  `).run(`stk_${crypto.randomUUID().slice(0, 12)}`, category, currentCount, currentCount, nowIso);

  return { category, autonomous_enabled: true };
}

export function analyzeFeedbackPatterns(db: DatabaseSync) {
  const rows = db
    .prepare("SELECT * FROM feedback_history ORDER BY created_at DESC LIMIT 200")
    .all() as Array<Record<string, unknown>>;

  const reasonCounts: Record<string, number> = {};
  const byCategory: Record<string, { total: number; edited: number; rejected: number; approved_unchanged: number }> = {};

  for (const r of rows) {
    const cat = String(r.predicted_category);
    byCategory[cat] ??= { total: 0, edited: 0, rejected: 0, approved_unchanged: 0 };
    byCategory[cat].total += 1;
    if (r.approval_outcome === "approved_unchanged") byCategory[cat].approved_unchanged += 1;
    if (r.approval_outcome === "edited_and_sent") byCategory[cat].edited += 1;
    if (r.approval_outcome === "rejected") byCategory[cat].rejected += 1;

    const reason = String(r.correction_reason ?? "").trim();
    if (reason) {
      reasonCounts[reason] = (reasonCounts[reason] ?? 0) + 1;
    }
  }

  const recurringCorrections = Object.entries(reasonCounts)
    .sort((a, b) => b[1] - a[1])
    .map(([reason, count]) => ({ reason, count }));

  return {
    total_feedback_records: rows.length,
    by_category: byCategory,
    recurring_corrections: recurringCorrections,
    recent_feedback: rows.slice(0, 30),
  };
}
