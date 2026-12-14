import { useEffect, useState } from "react";
import { Mail, Sparkles, Check, Edit3, XCircle, AlertOctagon, ShieldCheck, Lock } from "lucide-react";
import { apiJson, TASK2_URL } from "../api";

interface EmailItem {
  id: string;
  customer_name: string;
  customer_email: string;
  subject: string;
  body: string;
  dataset_category: string;
  expected_risk_level: string;
  status: string;
  latest_draft: {
    id: string;
    predicted_category: string;
    customer_intent: string;
    urgency: string;
    risk_level: string;
    kb_status: string;
    suggested_response: string;
    retrieved_sources: Array<{ title: string; url: string; section_heading?: string }>;
    mandatory_human_approval: boolean;
    validation_passed: boolean;
    suggested_next_action: string;
    ai_mode: string;
  } | null;
}

interface ApprovalCategory {
  category: string;
  consecutive_unchanged_approvals: number;
  total_approvals: number;
  total_edits_or_rejects: number;
  eligible_for_trial: boolean;
  autonomous_enabled: boolean;
  safety_locked: boolean;
  last_event: string;
}

export function InboxAgentPage() {
  const [emails, setEmails] = useState<EmailItem[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [filterCat, setFilterCat] = useState("");
  const [editedText, setEditedText] = useState("");
  const [correctionReason, setCorrectionReason] = useState("");
  const [approvals, setApprovals] = useState<{ threshold: number; categories: ApprovalCategory[] }>({
    threshold: 20,
    categories: [],
  });
  const [feedback, setFeedback] = useState<{
    total_feedback_records: number;
    recurring_corrections: Array<{ reason: string; count: number }>;
    recent_feedback: Array<Record<string, unknown>>;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function loadData(keepSelection = true) {
    try {
      const [emRes, appRes, fbRes] = await Promise.all([
        apiJson<{ emails: EmailItem[] }>(`${TASK2_URL}/emails`),
        apiJson<{ threshold: number; categories: ApprovalCategory[] }>(`${TASK2_URL}/approvals/status`),
        apiJson<{
          total_feedback_records: number;
          recurring_corrections: Array<{ reason: string; count: number }>;
          recent_feedback: Array<Record<string, unknown>>;
        }>(`${TASK2_URL}/feedback`),
      ]);
      const emailList = emRes.emails ?? [];
      setEmails(emailList);
      setApprovals({ threshold: appRes.threshold ?? 20, categories: appRes.categories ?? [] });
      setFeedback({
        total_feedback_records: fbRes.total_feedback_records ?? 0,
        recurring_corrections: fbRes.recurring_corrections ?? [],
        recent_feedback: fbRes.recent_feedback ?? [],
      });
      if (!keepSelection || !selectedId) {
        if (emailList[0]) {
          setSelectedId(emailList[0].id);
          setEditedText(emailList[0].latest_draft?.suggested_response ?? "");
        }
      } else {
        const cur = emailList.find((e) => e.id === selectedId);
        if (cur?.latest_draft) {
          setEditedText(cur.latest_draft.suggested_response);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed loading Inbox Agent");
    }
  }

  useEffect(() => {
    void loadData(false);
  }, []);

  const selected = emails.find((e) => e.id === selectedId) ?? null;
  const filteredEmails = filterCat ? emails.filter((e) => e.dataset_category === filterCat) : emails;

  async function handleProcess() {
    if (!selected) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await apiJson<{ draft: { suggested_response: string } }>(
        `${TASK2_URL}/emails/${selected.id}/process`,
        { method: "POST" }
      );
      setEditedText(res.draft.suggested_response);
      await loadData(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Processing failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleReview(action: "approve_send" | "edit_send" | "reject" | "escalate") {
    if (!selected?.latest_draft) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await apiJson<{ simulated_delivery_notice: string; streak: { new_count: number; threshold: number } }>(
        `${TASK2_URL}/emails/${selected.id}/review`,
        {
          method: "POST",
          body: JSON.stringify({
            draft_id: selected.latest_draft.id,
            action,
            edited_response: action === "edit_send" ? editedText : undefined,
            correction_reason: correctionReason,
            reviewer_name: "Consultant",
          }),
        }
      );
      setNotice(
        res.simulated_delivery_notice ||
          `Action '${action}' recorded. Category streak: ${res.streak.new_count}/${res.streak.threshold}.`
      );
      setCorrectionReason("");
      await loadData(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleAutonomous(cat: string, enabled: boolean) {
    setError("");
    try {
      await apiJson(`${TASK2_URL}/approvals/${cat}/autonomous`, {
        method: "POST",
        body: JSON.stringify({ enabled }),
      });
      await loadData(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Toggle failed");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Inbox Agent (Task 2)</h1>
          <p className="text-sm text-slate-600">
            Classifies customer emails, queries Task 1 Knowledge Brain, enforces safety guardrails, and tracks the 20-approval rule.
          </p>
        </div>
        <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-medium text-amber-800">
          Simulated Email Sending Environment (No live SMTP dispatch)
        </span>
      </div>

      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800">{error}</div>}
      {notice && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{notice}</div>}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Email List */}
        <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex items-center justify-between gap-2 pb-3 border-b border-slate-100">
            <span className="text-sm font-semibold text-slate-800">Inbox ({filteredEmails.length})</span>
            <select
              value={filterCat}
              onChange={(e) => setFilterCat(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
            >
              <option value="">All Categories</option>
              <option value="how_to">how_to</option>
              <option value="troubleshooting">troubleshooting</option>
              <option value="project_request">project_request</option>
              <option value="refund_cancellation">refund_cancellation</option>
              <option value="complaint">complaint</option>
              <option value="quotation">quotation</option>
              <option value="follow_up">follow_up</option>
            </select>
          </div>
          <div className="mt-2 max-h-[540px] divide-y divide-slate-100 overflow-y-auto">
            {filteredEmails.map((em) => (
              <button
                key={em.id}
                onClick={() => {
                  setSelectedId(em.id);
                  setEditedText(em.latest_draft?.suggested_response ?? "");
                  setNotice("");
                }}
                className={`w-full text-left p-2.5 rounded-lg transition ${
                  em.id === selectedId ? "bg-indigo-50 border border-indigo-200" : "hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-mono text-slate-500">{em.id}</span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-slate-700">{em.status}</span>
                </div>
                <div className="mt-1 font-medium text-xs text-slate-900 line-clamp-1">{em.subject}</div>
                <div className="mt-0.5 flex items-center justify-between text-[11px] text-slate-500">
                  <span>{em.customer_name}</span>
                  <span>{em.dataset_category}</span>
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Selected Email + AI Draft + Approval Controls */}
        <div className="lg:col-span-8 space-y-4">
          {selected ? (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-3">
                <div>
                  <div className="text-xs font-mono text-slate-500">
                    {selected.id} · From {selected.customer_name} ({selected.customer_email || "customer"})
                  </div>
                  <h2 className="mt-0.5 text-lg font-semibold text-slate-900">{selected.subject}</h2>
                </div>
                <button
                  onClick={() => void handleProcess()}
                  disabled={busy}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {busy ? "Processing..." : selected.latest_draft ? "Re-Generate Draft" : "Generate AI Draft"}
                </button>
              </div>

              <div className="rounded-lg bg-slate-50 p-3.5 text-sm text-slate-800 whitespace-pre-wrap">
                {selected.body}
              </div>

              {selected.latest_draft ? (
                <div className="space-y-4 border-t border-slate-100 pt-4">
                  <div className="flex flex-wrap gap-2 text-xs">
                    <span className="rounded-full bg-indigo-100 px-2.5 py-1 font-medium text-indigo-800">
                      Category: {selected.latest_draft.predicted_category}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-800">
                      Urgency: {selected.latest_draft.urgency}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-1 font-medium ${
                        ["high", "critical"].includes(selected.latest_draft.risk_level)
                          ? "bg-rose-100 text-rose-800"
                          : "bg-emerald-100 text-emerald-800"
                      }`}
                    >
                      Risk: {selected.latest_draft.risk_level}
                    </span>
                    <span className="rounded-full bg-blue-100 px-2.5 py-1 font-medium text-blue-800">
                      KB Status: {selected.latest_draft.kb_status}
                    </span>
                  </div>

                  {selected.latest_draft.retrieved_sources.length > 0 && (
                    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                      <div className="font-semibold text-slate-700">Retrieved Knowledge Brain Evidence:</div>
                      <ul className="mt-1 space-y-1">
                        {selected.latest_draft.retrieved_sources.map((src, i) => (
                          <li key={i}>
                            • <span className="font-medium">{src.title}</span> —{" "}
                            <span className="text-indigo-700">{src.url}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  <div>
                    <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                      AI Suggested Response (Editable)
                    </label>
                    <textarea
                      rows={7}
                      value={editedText}
                      onChange={(e) => setEditedText(e.target.value)}
                      className="mt-1.5 w-full rounded-lg border border-slate-300 p-3 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
                    />
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={correctionReason}
                      onChange={(e) => setCorrectionReason(e.target.value)}
                      placeholder="Correction / rejection reason (optional, logged for prompt learning)..."
                      className="min-w-[220px] flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                    />
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => void handleReview("approve_send")}
                      disabled={busy || selected.status === "approved_sent"}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-50"
                    >
                      <Check className="h-3.5 w-3.5" /> Approve & Send (Simulated)
                    </button>
                    <button
                      onClick={() => void handleReview("edit_send")}
                      disabled={busy || selected.status === "approved_sent"}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                    >
                      <Edit3 className="h-3.5 w-3.5" /> Edit & Send (Simulated)
                    </button>
                    <button
                      onClick={() => void handleReview("reject")}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-2 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-50"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Reject
                    </button>
                    <button
                      onClick={() => void handleReview("escalate")}
                      disabled={busy}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-xs font-medium text-white hover:bg-amber-700 disabled:opacity-50"
                    >
                      <AlertOctagon className="h-3.5 w-3.5" /> Escalate to Expert
                    </button>
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
                  <Mail className="mx-auto h-6 w-6 text-slate-400 mb-2" />
                  Click <strong>Generate AI Draft</strong> to classify this email and query Task 1 Knowledge Brain.
                </div>
              )}
            </div>
          ) : null}

          {/* 20-Consecutive-Approval Progress & Feedback History */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
                <ShieldCheck className="h-4 w-4 text-indigo-600" />
                20-Consecutive-Approval Tracker
              </h3>
              <div className="mt-3 space-y-2.5">
                {approvals.categories.map((cat) => {
                  const pct = Math.min(100, (cat.consecutive_unchanged_approvals / approvals.threshold) * 100);
                  return (
                    <div key={cat.category} className="text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-medium text-slate-800">{cat.category}</span>
                        <div className="flex items-center gap-2">
                          <span className="text-slate-600">
                            {cat.consecutive_unchanged_approvals}/{approvals.threshold}
                          </span>
                          {cat.safety_locked ? (
                            <span className="inline-flex items-center gap-0.5 text-rose-600" title="High-risk category locked">
                              <Lock className="h-3 w-3" /> Locked
                            </span>
                          ) : cat.autonomous_enabled ? (
                            <button
                              onClick={() => void handleToggleAutonomous(cat.category, false)}
                              className="rounded bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700"
                            >
                              Disable Auto
                            </button>
                          ) : cat.eligible_for_trial ? (
                            <button
                              onClick={() => void handleToggleAutonomous(cat.category, true)}
                              className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700"
                            >
                              Enable Trial
                            </button>
                          ) : null}
                        </div>
                      </div>
                      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full ${cat.safety_locked ? "bg-rose-300" : "bg-indigo-600"}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-900">
                Feedback & Learning Log ({feedback?.total_feedback_records ?? 0})
              </h3>
              <div className="mt-2 max-h-56 space-y-2 overflow-y-auto text-xs">
                {feedback?.recent_feedback.length ? (
                  feedback.recent_feedback.slice(0, 10).map((f) => (
                    <div key={String(f.id)} className="rounded border border-slate-100 bg-slate-50 p-2">
                      <div className="flex justify-between font-medium">
                        <span>{String(f.email_id)} ({String(f.predicted_category)})</span>
                        <span className="text-indigo-700">{String(f.approval_outcome)}</span>
                      </div>
                      {String(f.correction_reason || "") && (
                        <div className="mt-0.5 text-slate-600">Reason: {String(f.correction_reason)}</div>
                      )}
                    </div>
                  ))
                ) : (
                  <p className="text-slate-500">Approve, edit, or reject drafts to build audit & learning history.</p>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
