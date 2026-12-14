import { useEffect, useState } from "react";
import { Play, CheckCircle2, XCircle, RefreshCw } from "lucide-react";
import { apiJson, TASK1_URL, TASK2_URL, TASK3_URL } from "../api";

interface EvalRunRow {
  id: string;
  test_id: string;
  input_text?: string;
  expected_output?: string;
  actual_output?: string;
  model: string;
  prompt_version: string;
  ai_mode: string;
  quality_score: number;
  latency_ms: number;
  estimated_cost_usd: number;
  passed: boolean;
  failure_reason: string;
  metrics: Record<string, unknown>;
}

export function EvaluationPage() {
  const [selectedTask, setSelectedTask] = useState<"task1" | "task2" | "task3">("task1");
  const [runsByTask, setRunsByTask] = useState<Record<"task1" | "task2" | "task3", EvalRunRow[]>>({
    task1: [],
    task2: [],
    task3: [],
  });
  const [runningTask, setRunningTask] = useState<string>("");
  const [error, setError] = useState("");

  async function loadAll() {
    setError("");
    const [r1, r2, r3] = await Promise.allSettled([
      apiJson<{ runs: EvalRunRow[] }>(`${TASK1_URL}/evaluation/results`),
      apiJson<{ runs: EvalRunRow[] }>(`${TASK2_URL}/evaluation/results`),
      apiJson<{ runs: EvalRunRow[] }>(`${TASK3_URL}/evaluation/results`),
    ]);
    setRunsByTask({
      task1: r1.status === "fulfilled" && Array.isArray(r1.value.runs) ? r1.value.runs : [],
      task2: r2.status === "fulfilled" && Array.isArray(r2.value.runs) ? r2.value.runs : [],
      task3: r3.status === "fulfilled" && Array.isArray(r3.value.runs) ? r3.value.runs : [],
    });
  }

  useEffect(() => {
    void loadAll();
  }, []);

  async function runEval(task: "task1" | "task2" | "task3") {
    setRunningTask(task);
    setError("");
    try {
      const url = task === "task1" ? TASK1_URL : task === "task2" ? TASK2_URL : TASK3_URL;
      await apiJson(`${url}/evaluation/run`, { method: "POST" });
      await loadAll();
      setSelectedTask(task);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation failed");
    } finally {
      setRunningTask("");
    }
  }

  const currentRuns = runsByTask[selectedTask];

  // Aggregate model comparison
  const modelMap: Record<
    string,
    { total: number; passed: number; qualitySum: number; latencySum: number; costSum: number }
  > = {};
  for (const r of currentRuns) {
    modelMap[r.model] ??= { total: 0, passed: 0, qualitySum: 0, latencySum: 0, costSum: 0 };
    modelMap[r.model].total += 1;
    if (r.passed) modelMap[r.model].passed += 1;
    modelMap[r.model].qualitySum += Number(r.quality_score || 0);
    modelMap[r.model].latencySum += Number(r.latency_ms || 0);
    modelMap[r.model].costSum += Number(r.estimated_cost_usd || 0);
  }

  const failedCases = currentRuns.filter((r) => !r.passed);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Evaluation & Model Benchmarks</h1>
          <p className="text-sm text-slate-600">
            Compares candidate Claude configurations on quality, latency, estimated cost, reliability, and failure modes.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {(["task1", "task2", "task3"] as const).map((t) => (
            <button
              key={t}
              onClick={() => void runEval(t)}
              disabled={Boolean(runningTask)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {runningTask === t ? `Running ${t}...` : `Run ${t.toUpperCase()} Eval`}
            </button>
          ))}
          <button
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
      </div>

      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800">{error}</div>}

      {/* Task Tabs */}
      <div className="flex gap-2">
        {[
          { id: "task1", label: `Task 1: Knowledge Brain (${runsByTask.task1.length})` },
          { id: "task2", label: `Task 2: Inbox Agent (${runsByTask.task2.length})` },
          { id: "task3", label: `Task 3: Meeting to Scope (${runsByTask.task3.length})` },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setSelectedTask(tab.id as typeof selectedTask)}
            className={`rounded-lg px-3.5 py-2 text-xs font-semibold ${
              selectedTask === tab.id ? "bg-slate-900 text-white" : "bg-white border border-slate-200 text-slate-700"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Model Comparison Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {Object.entries(modelMap).map(([modelName, stats]) => (
          <div key={modelName} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900 font-mono">{modelName}</h2>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700">
                {((stats.passed / stats.total) * 100).toFixed(1)}% Pass Rate ({stats.passed}/{stats.total})
              </span>
            </div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs">
              <div className="rounded-lg bg-slate-50 p-2.5">
                <div className="text-slate-500">Avg Quality</div>
                <div className="mt-1 text-lg font-bold text-slate-900">
                  {(stats.qualitySum / stats.total).toFixed(2)}
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <div className="text-slate-500">Avg Latency</div>
                <div className="mt-1 text-lg font-bold text-slate-900">
                  {Math.round(stats.latencySum / stats.total)} ms
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <div className="text-slate-500">Est. Cost</div>
                <div className="mt-1 text-lg font-bold text-slate-900">${stats.costSum.toFixed(4)}</div>
              </div>
            </div>
          </div>
        ))}
        {Object.keys(modelMap).length === 0 && (
          <div className="md:col-span-2 rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
            No evaluation runs recorded yet for {selectedTask.toUpperCase()}. Click "Run {selectedTask.toUpperCase()} Eval" above.
          </div>
        )}
      </div>

      {/* Failure Analysis */}
      {failedCases.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs">
          <h3 className="font-semibold text-amber-900">Failure Analysis ({failedCases.length} failed runs)</h3>
          <div className="mt-2 max-h-40 space-y-1.5 overflow-y-auto">
            {failedCases.slice(0, 12).map((fc) => (
              <div key={fc.id} className="rounded bg-white/80 p-2 text-amber-950">
                <strong>{fc.test_id}</strong> ({fc.model}): {fc.failure_reason}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Detailed Runs Table */}
      {currentRuns.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm overflow-x-auto">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">Executed Test Cases</h3>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3">Test ID</th>
                <th className="py-2 pr-3">Model</th>
                <th className="py-2 pr-3">Input</th>
                <th className="py-2 pr-3">Quality</th>
                <th className="py-2 pr-3">Latency</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {currentRuns.slice(0, 50).map((r) => (
                <tr key={r.id}>
                  <td className="py-2 pr-3 font-mono font-medium text-slate-800">{r.test_id}</td>
                  <td className="py-2 pr-3 font-mono text-[11px] text-slate-600">{r.model}</td>
                  <td className="py-2 pr-3 max-w-xs truncate text-slate-700">{r.input_text || "—"}</td>
                  <td className="py-2 pr-3 font-semibold">{r.quality_score.toFixed(2)}</td>
                  <td className="py-2 pr-3">{r.latency_ms} ms</td>
                  <td className="py-2 pr-3">
                    {r.passed ? (
                      <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Pass
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-rose-700 font-medium">
                        <XCircle className="h-3.5 w-3.5" /> Fail
                      </span>
                    )}
                  </td>
                  <td className="py-2 text-slate-500 max-w-xs truncate">{r.failure_reason || r.ai_mode}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
