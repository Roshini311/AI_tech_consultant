import { describe, it, expect } from "vitest";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createApp } from "../src/index.js";
import { KnowledgeLookupResult } from "../src/knowledge-client/client.js";
import { validateDraftSafety } from "../src/email/schemas.js";

function mockKbAnswered(): Promise<KnowledgeLookupResult> {
  return Promise.resolve({
    state: "answered",
    data: {
      query_id: "qry_test",
      question: "How to configure email forwarder",
      answer: "Go to Emails > Email Forwarders and add your destination address.",
      answer_status: "answered",
      source_article_titles: ["Email Forwarders"],
      source_urls: ["https://support.brilliantdirectories.com/support/solutions/articles/5000558373"],
      citations: [
        {
          article_id: "art1",
          title: "Email Forwarders",
          url: "https://support.brilliantdirectories.com/support/solutions/articles/5000558373",
          section_heading: "Setup",
          score: 0.91,
          source_type: "documentation",
        },
      ],
      relevant_image_references: [],
      confidence: 0.88,
      human_assistance_required: false,
      escalation_id: null,
      escalation_reason: "",
      ai_mode: "mock",
      model_used: "claude-sonnet-4-20250514",
      latency_ms: 12,
    },
  });
}

function mockKbUnavailable(): Promise<KnowledgeLookupResult> {
  return Promise.resolve({
    state: "unavailable",
    error: "Connection refused",
  });
}

describe("Task 2 Inbox Agent (Phase 6 & 7)", () => {
  it("loads 50 realistic emails, enforces KB unavailability guardrails, and prevents duplicate sends", async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "t2-inbox-"));
    const dbFile = path.join(tmpDir, "test.db");

    // First test with KB unavailable
    const { app: appDown, db: dbDown } = createApp(dbFile, mockKbUnavailable);
    const srvDown = appDown.listen(0);
    const portDown = (srvDown.address() as { port: number }).port;

    try {
      const listRes = await fetch(`http://127.0.0.1:${portDown}/emails`);
      const listJson = (await listRes.json()) as { total: number; emails: Array<{ id: string }> };
      expect(listJson.total).toBeGreaterThanOrEqual(50);

      // Process EM-001 while KB is unavailable -> must hold for human review, never fabricate product steps
      const procDown = await fetch(`http://127.0.0.1:${portDown}/emails/EM-001/process`, {
        method: "POST",
      });
      expect(procDown.status).toBe(200);
      const procDownJson = (await procDown.json()) as {
        kb_status: string;
        draft: { approval_requirement: string; suggested_response: string };
      };
      expect(procDownJson.kb_status).toBe("unavailable");
      expect(procDownJson.draft.approval_requirement).toBe("mandatory_human_review");
      expect(procDownJson.draft.suggested_response.toLowerCase()).toContain("unavailable");
    } finally {
      srvDown.close();
      dbDown.close();
    }

    // Re-open with healthy KB
    const { app, db } = createApp(dbFile, mockKbAnswered);
    const srv = app.listen(0);
    const port = (srv.address() as { port: number }).port;
    try {
      const procRes = await fetch(`http://127.0.0.1:${port}/emails/EM-001/process`, { method: "POST" });
      const procJson = (await procRes.json()) as {
        draft_id: string;
        kb_status: string;
        draft: { retrieved_source_references: Array<{ url: string }> };
      };
      expect(procJson.kb_status).toBe("answered");
      expect(procJson.draft.retrieved_source_references.length).toBe(1);

      // Safety guardrail check
      const unsafe = validateDraftSafety("We have processed your refund of $149 today!", "refund_cancellation");
      expect(unsafe.length).toBeGreaterThan(0);

      // Approve and send EM-001
      const rev1 = await fetch(`http://127.0.0.1:${port}/emails/EM-001/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          draft_id: procJson.draft_id,
          action: "approve_send",
          reviewer_name: "Tester",
        }),
      });
      expect(rev1.status).toBe(200);
      const rev1Json = (await rev1.json()) as { sending_mode: string; streak: { new_count: number } };
      expect(rev1Json.sending_mode).toBe("simulated");
      expect(rev1Json.streak.new_count).toBe(1);

      // Duplicate send must be blocked
      const dupRes = await fetch(`http://127.0.0.1:${port}/emails/EM-001/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ draft_id: procJson.draft_id, action: "approve_send" }),
      });
      expect(dupRes.status).toBe(400);
    } finally {
      srv.close();
      db.close();
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });

  it("enforces the 20-consecutive-approval rule, resets on edit, and locks high-risk categories", async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "t2-streak-"));
    const dbFile = path.join(tmpDir, "streak.db");
    const { app, db } = createApp(dbFile, mockKbAnswered);
    const srv = app.listen(0);
    const port = (srv.address() as { port: number }).port;

    try {
      // Create & approve 20 consecutive unchanged how_to drafts
      for (let i = 1; i <= 20; i++) {
        const createRes = await fetch(`http://127.0.0.1:${port}/emails`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            id: `STREAK-${i}`,
            customer_name: `User ${i}`,
            subject: `How to configure email forwarder #${i}`,
            body: `Where do I configure email forwarder settings for domain${i}.com?`,
          }),
        });
        expect(createRes.status).toBe(201);

        const procRes = await fetch(`http://127.0.0.1:${port}/emails/STREAK-${i}/process`, {
          method: "POST",
        });
        const proc = (await procRes.json()) as { draft_id: string };

        const revRes = await fetch(`http://127.0.0.1:${port}/emails/STREAK-${i}/review`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ draft_id: proc.draft_id, action: "approve_send" }),
        });
        expect(revRes.status).toBe(200);
      }

      // Check eligibility -> eligible_for_trial = true, autonomous_enabled still false until explicit config
      const status1 = (await (await fetch(`http://127.0.0.1:${port}/approvals/status`)).json()) as {
        categories: Array<{
          category: string;
          consecutive_unchanged_approvals: number;
          eligible_for_trial: boolean;
          autonomous_enabled: boolean;
        }>;
      };
      const howTo = status1.categories.find((c) => c.category === "how_to")!;
      expect(howTo.consecutive_unchanged_approvals).toBe(20);
      expect(howTo.eligible_for_trial).toBe(true);
      expect(howTo.autonomous_enabled).toBe(false);

      // Explicitly enable autonomous trial for how_to
      const enableRes = await fetch(`http://127.0.0.1:${port}/approvals/how_to/autonomous`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: true }),
      });
      expect(enableRes.status).toBe(200);

      // Safety-locked category (refund_cancellation) must NEVER allow autonomous enable
      const lockRes = await fetch(`http://127.0.0.1:${port}/approvals/refund_cancellation/autonomous`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: true }),
      });
      expect(lockRes.status).toBe(400);

      // Editing a how_to draft resets consecutive count to 0 and disables autonomous_enabled
      await fetch(`http://127.0.0.1:${port}/emails`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: "STREAK-EDIT",
          customer_name: "Editor",
          subject: "How to configure email forwarder",
          body: "How do I set up email forwarders?",
        }),
      });
      const procEdit = (await (
        await fetch(`http://127.0.0.1:${port}/emails/STREAK-EDIT/process`, { method: "POST" })
      ).json()) as { draft_id: string };
      const revEdit = (await (
        await fetch(`http://127.0.0.1:${port}/emails/STREAK-EDIT/review`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            draft_id: procEdit.draft_id,
            action: "edit_send",
            edited_response: "Custom human-edited email response with extra clarity.",
            correction_reason: "Added domain verification caveat",
          }),
        })
      ).json()) as { streak: { new_count: number; autonomous_enabled: boolean } };

      expect(revEdit.streak.new_count).toBe(0);
      expect(revEdit.streak.autonomous_enabled).toBe(false);

      // Run 21-case Task 2 evaluation suite
      const evalRes = await fetch(`http://127.0.0.1:${port}/evaluation/run`, { method: "POST" });
      expect(evalRes.status).toBe(200);
      const evalJson = (await evalRes.json()) as { cases_evaluated: number; total_runs: number };
      expect(evalJson.cases_evaluated).toBeGreaterThanOrEqual(20);
      expect(evalJson.total_runs).toBeGreaterThanOrEqual(40);
    } finally {
      srv.close();
      db.close();
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
