import { useEffect, useState } from "react";
import { BookOpen, Mail, FileText, BarChart3, AlertTriangle, CheckCircle2, RefreshCw } from "lucide-react";
import { apiJson, TASK1_URL, TASK2_URL, TASK3_URL } from "../api";

interface OverviewProps {
  onNavigate: (tab: "overview" | "knowledge" | "inbox" | "meeting" | "evaluation") => void;
}

export function OverviewPage({ onNavigate }: OverviewProps) {
  const [t1Health, setT1Health] = useState<Record<string, unknown> | null>(null);
  const [t1Ingest, setT1Ingest] = useState<Record<string, unknown> | null>(null);
  const [t2Health, setT2Health] = useState<Record<string, unknown> | null>(null);
  const [t3Health, setT3Health] = useState<Record<string, unknown> | null>(null);
  const [evalCounts, setEvalCounts] = useState<{ t1: number; t2: number; t3: number }>({ t1: 0, t2: 0, t3: 0 });
  const [loading, setLoading] = useState(true);

  async function loadAll() {
    setLoading(true);
    const [h1, ing1, h2, h3, e1, e2, e3] = await Promise.allSettled([
      apiJson<Record<string, unknown>>(`${TASK1_URL}/health`),
      apiJson<Record<string, unknown>>(`${TASK1_URL}/ingestion/status`),
      apiJson<Record<string, unknown>>(`${TASK2_URL}/health`),
      apiJson<Record<string, unknown>>(`${TASK3_URL}/health`),
      apiJson<{ executed_count: number }>(`${TASK1_URL}/evaluation/results`),
      apiJson<{ executed_count: number }>(`${TASK2_URL}/evaluation/results`),
      apiJson<{ executed_count: number }>(`${TASK3_URL}/evaluation/results`),
    ]);
    setT1Health(h1.status === "fulfilled" ? h1.value : null);
    setT1Ingest(ing1.status === "fulfilled" ? ing1.value : null);
    setT2Health(h2.status === "fulfilled" ? h2.value : null);
    setT3Health(h3.status === "fulfilled" ? h3.value : null);
    setEvalCounts({
      t1: e1.status === "fulfilled" ? Number(e1.value.executed_count || 0) : 0,
      t2: e2.status === "fulfilled" ? Number(e2.value.executed_count || 0) : 0,
      t3: e3.status === "fulfilled" ? Number(e3.value.executed_count || 0) : 0,
    });
    setLoading(false);
  }

  useEffect(() => {
    void loadAll();
  }, []);

  const latestRun = (t1Ingest?.latest_run as Record<string, unknown> | null) ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Executive Operations Dashboard</h1>
          <p className="text-sm text-slate-600">
            Connected multi-service AI Tech Consultant system powered by Task 1 Knowledge Brain.
          </p>
        </div>
        <button
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
          Refresh Metrics
        </button>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div
          onClick={() => onNavigate("knowledge")}
          className="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-semibold uppercase tracking-wider">Knowledge Brain</span>
            <BookOpen className="h-4 w-4 text-indigo-600" />
          </div>
          <div className="mt-3 text-3xl font-bold text-slate-900">
            {String(t1Health?.articles_active ?? "—")}
          </div>
          <div className="mt-1 text-xs text-slate-600">
            Active articles · {String(t1Health?.chunks_indexed ?? 0)} chunks · {String(t1Health?.images_processed ?? 0)} screenshots
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2 text-xs">
            <span className="text-slate-500">Questions answered: {String(t1Health?.queries_answered ?? 0)}</span>
            <span className="font-medium text-amber-600">
              {String(t1Health?.open_escalations ?? 0)} open escalations
            </span>
          </div>
        </div>

        <div
          onClick={() => onNavigate("inbox")}
          className="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-semibold uppercase tracking-wider">Inbox Agent</span>
            <Mail className="h-4 w-4 text-blue-600" />
          </div>
          <div className="mt-3 text-3xl font-bold text-slate-900">
            {String(t2Health?.emails_total ?? "—")}
          </div>
          <div className="mt-1 text-xs text-slate-600">
            Total customer emails ({String(t2Health?.email_sending_mode ?? "simulated")} dispatch)
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2 text-xs">
            <span className="font-medium text-amber-600">
              {String(t2Health?.pending_approvals ?? 0)} pending approvals
            </span>
            <span className="text-slate-500">{String(t2Health?.feedback_records ?? 0)} reviewed</span>
          </div>
        </div>

        <div
          onClick={() => onNavigate("meeting")}
          className="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-semibold uppercase tracking-wider">Meeting to Scope</span>
            <FileText className="h-4 w-4 text-emerald-600" />
          </div>
          <div className="mt-3 text-3xl font-bold text-slate-900">
            {String(t3Health?.projects_count ?? "—")}
          </div>
          <div className="mt-1 text-xs text-slate-600">
            Active client projects · {String(t3Health?.meetings_count ?? 0)} transcripts processed
          </div>
          <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2 text-xs">
            <span className="font-medium text-amber-600">
              {String(t3Health?.pending_approvals ?? 0)} pending proposal approvals
            </span>
            <span className="text-slate-500">5-agent pipeline</span>
          </div>
        </div>

        <div
          onClick={() => onNavigate("evaluation")}
          className="cursor-pointer rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-indigo-300"
        >
          <div className="flex items-center justify-between text-slate-500">
            <span className="text-xs font-semibold uppercase tracking-wider">Evaluation Suite</span>
            <BarChart3 className="h-4 w-4 text-violet-600" />
          </div>
          <div className="mt-3 text-3xl font-bold text-slate-900">
            {evalCounts.t1 + evalCounts.t2 + evalCounts.t3}
          </div>
          <div className="mt-1 text-xs text-slate-600">Executed benchmark runs across tasks</div>
          <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2 text-xs text-slate-500">
            <span>T1: {evalCounts.t1}</span>
            <span>T2: {evalCounts.t2}</span>
            <span>T3: {evalCounts.t3}</span>
          </div>
        </div>
      </div>

      {/* Service Integration & Ingestion Summary */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">Latest Knowledge Ingestion Sync</h2>
          {latestRun ? (
            <div className="mt-3 space-y-2 text-sm text-slate-700">
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Run ID</span>
                <span className="font-mono text-xs">{String(latestRun.id)}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-500">Status</span>
                <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700">
                  <CheckCircle2 className="h-3.5 w-3.5" /> {String(latestRun.status)}
                </span>
              </div>
              <div className="grid grid-cols-4 gap-2 pt-2 text-center">
                <div className="rounded-lg bg-slate-50 p-2">
                  <div className="text-lg font-semibold text-emerald-700">{String(latestRun.new_count)}</div>
                  <div className="text-[11px] text-slate-500">Added</div>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <div className="text-lg font-semibold text-blue-700">{String(latestRun.updated_count)}</div>
                  <div className="text-[11px] text-slate-500">Updated</div>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <div className="text-lg font-semibold text-slate-700">{String(latestRun.removed_count)}</div>
                  <div className="text-[11px] text-slate-500">Removed</div>
                </div>
                <div className="rounded-lg bg-slate-50 p-2">
                  <div className="text-lg font-semibold text-rose-700">{String(latestRun.failed_count)}</div>
                  <div className="text-[11px] text-slate-500">Failed</div>
                </div>
              </div>
            </div>
          ) : (
            <div className="mt-3 rounded-lg bg-slate-50 p-4 text-sm text-slate-600">
              No ingestion runs recorded yet. Open <strong>Knowledge Brain</strong> to crawl articles from the sitemap.
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">Service Topology & Health</h2>
          <div className="mt-3 space-y-2.5 text-sm">
            {[
              { name: "Task 1: Knowledge Brain (FastAPI :8001)", health: t1Health },
              { name: "Task 2: Inbox Agent (Express/TS :8002)", health: t2Health },
              { name: "Task 3: Meeting to Scope (FastAPI :8003)", health: t3Health },
            ].map((svc) => (
              <div key={svc.name} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3.5 py-2.5">
                <span className="font-medium text-slate-800">{svc.name}</span>
                {svc.health ? (
                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700">
                    <span className="h-2 w-2 rounded-full bg-emerald-500" />
                    Online ({String(svc.health.ai_mode)} mode)
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 text-xs font-medium text-rose-700">
                    <AlertTriangle className="h-3.5 w-3.5" /> Offline
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
