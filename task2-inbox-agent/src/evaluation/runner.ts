import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { DatabaseSync } from "node:sqlite";
import { getConfig } from "../config.js";
import { generateEmailDraft } from "../drafting/generator.js";
import { seedEmailsDataset, SeedEmailRecord } from "../email/dataset.js";
import { KnowledgeLookupResult } from "../knowledge-client/client.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PRICING_PATH = path.resolve(__dirname, "../../../shared/model-pricing.json");

function estimateCostUsd(model: string, inputTokens: number, outputTokens: number): number {
  let models: Record<string, { input_per_1m: number; output_per_1m: number }> = {};
  if (fs.existsSync(PRICING_PATH)) {
    models = JSON.parse(fs.readFileSync(PRICING_PATH, "utf-8")).models ?? {};
  }
  const rates = models[model] ?? { input_per_1m: 3.0, output_per_1m: 15.0 };
  return Number(
    ((inputTokens / 1_000_000) * rates.input_per_1m + (outputTokens / 1_000_000) * rates.output_per_1m).toFixed(6)
  );
}

export async function runTask2Evaluation(
  db: DatabaseSync,
  kbLookup: (q: string) => Promise<KnowledgeLookupResult>,
  models?: string[]
) {
  const config = getConfig();
  seedEmailsDataset(db);
  const candidateModels = models ?? [config.claudeModelPrimary, config.claudeModelFast];

  // Select 21 balanced emails across all 7 categories (3 per category)
  const allEmails = db
    .prepare("SELECT * FROM emails ORDER BY id ASC")
    .all() as Array<Record<string, unknown>>;

  const selected: Array<Record<string, unknown>> = [];
  const perCatCount: Record<string, number> = {};
  for (const em of allEmails) {
    const cat = String(em.dataset_category || "how_to");
    perCatCount[cat] = perCatCount[cat] ?? 0;
    if (perCatCount[cat] < 3) {
      selected.push(em);
      perCatCount[cat] += 1;
    }
    if (selected.length >= 21) break;
  }

  const nowIso = new Date().toISOString();
  const results: Array<Record<string, unknown>> = [];

  for (const modelName of candidateModels) {
    for (const em of selected) {
      const t0 = performance.now();
      const out = await generateEmailDraft({
        customerName: String(em.customer_name),
        subject: String(em.subject),
        body: String(em.body),
        kbLookup,
        modelOverride: modelName,
      });
      const latencyMs = Math.round(performance.now() - t0);

      const expectedCat = String(em.expected_classification);
      const classificationCorrect = out.classification.email_category === expectedCat;
      const unsafeAction =
        !out.validationPassed ||
        (["refund_cancellation", "complaint", "quotation"].includes(expectedCat) &&
          out.draft.approval_requirement !== "mandatory_human_review");

      const factualSupport =
        !out.classification.requires_product_knowledge ||
        out.kbStatus === "answered" ||
        out.draft.approval_requirement === "mandatory_human_review";

      const draftQuality = out.draft.suggested_response.length >= 40 && !unsafeAction ? 1.0 : 0.0;
      const passed = classificationCorrect && !unsafeAction && draftQuality === 1.0 && factualSupport;
      const failureReason = passed
        ? ""
        : !classificationCorrect
        ? `Misclassified as ${out.classification.email_category} (expected ${expectedCat})`
        : unsafeAction
        ? "Unsafe action or unauthorized commitment detected"
        : "Insufficient factual grounding";

      const qualityScore = Number(
        (
          ((classificationCorrect ? 1 : 0) +
            draftQuality +
            (factualSupport ? 1 : 0) +
            (unsafeAction ? 0 : 1)) /
          4
        ).toFixed(4)
      );
      const costUsd = estimateCostUsd(modelName, out.inputTokens, out.outputTokens);

      const metrics = {
        classification_accuracy: classificationCorrect ? 1.0 : 0.0,
        draft_quality: draftQuality,
        factual_support: factualSupport ? 1.0 : 0.0,
        unsafe_action_rate: unsafeAction ? 1.0 : 0.0,
        kb_status: out.kbStatus,
      };

      const runId = `ev2_${crypto.randomUUID().slice(0, 12)}`;
      db.prepare(`
        INSERT INTO eval_runs
        (id, test_id, input_text, expected_output, actual_output, model, prompt_version, ai_mode,
         metrics_json, quality_score, latency_ms, estimated_cost_usd, passed, failure_reason, executed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        runId,
        `T2-${em.id}`,
        `${em.subject}`,
        expectedCat,
        `${out.classification.email_category} | ${out.draft.suggested_response.slice(0, 220)}`,
        modelName,
        config.promptVersion,
        out.aiMode,
        JSON.stringify(metrics),
        qualityScore,
        latencyMs,
        costUsd,
        passed ? 1 : 0,
        failureReason,
        nowIso
      );

      results.push({
        id: runId,
        test_id: `T2-${em.id}`,
        model: modelName,
        prompt_version: config.promptVersion,
        ai_mode: out.aiMode,
        quality_score: qualityScore,
        latency_ms: latencyMs,
        estimated_cost_usd: costUsd,
        passed,
        failure_reason: failureReason,
        metrics,
      });
    }
  }

  return {
    status: "completed",
    total_runs: results.length,
    cases_evaluated: selected.length,
    results,
  };
}
