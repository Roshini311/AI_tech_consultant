import { useEffect, useState } from "react";
import { Search, AlertCircle, CheckCircle2, ExternalLink, RefreshCw, Image as ImageIcon, Play } from "lucide-react";
import { apiJson, TASK1_URL } from "../api";

interface QueryResp {
  query_id: string;
  question: string;
  answer: string;
  answer_status: string;
  source_article_titles: string[];
  source_urls: string[];
  citations: Array<{ title: string; url: string; section_heading: string; score: number; source_type: string }>;
  relevant_image_references: Array<{ image_id: string; image_url: string; local_path?: string; alt_text: string; section_heading: string }>;
  confidence: number | null;
  human_assistance_required: boolean;
  escalation_id: string | null;
  escalation_reason: string;
  ai_mode: string;
  model_used: string;
  latency_ms: number;
}

export function KnowledgeBrainPage() {
  const [question, setQuestion] = useState("Where do I add brand social media links in General Settings?");
  const [mode, setMode] = useState<"hybrid" | "semantic" | "keyword">("hybrid");
  const [querying, setQuerying] = useState(false);
  const [result, setResult] = useState<QueryResp | null>(null);
  const [error, setError] = useState("");

  const [ingestionStatus, setIngestionStatus] = useState<Record<string, unknown> | null>(null);
  const [articles, setArticles] = useState<Array<Record<string, unknown>>>([]);
  const [escalations, setEscalations] = useState<Array<Record<string, unknown>>>([]);
  const [expertKnowledge, setExpertKnowledge] = useState<Array<Record<string, unknown>>>([]);
  const [crawlLimit, setCrawlLimit] = useState(15);
  const [crawling, setCrawling] = useState(false);

  const [resolveId, setResolveId] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("Senior AI Consultant");
  const [approvedAnswer, setApprovedAnswer] = useState("");

  async function refreshState() {
    try {
      const [st, art, esc] = await Promise.all([
        apiJson<Record<string, unknown>>(`${TASK1_URL}/ingestion/status`),
        apiJson<{ articles: Array<Record<string, unknown>> }>(`${TASK1_URL}/articles?limit=30`),
        apiJson<{ escalations: Array<Record<string, unknown>>; expert_knowledge: Array<Record<string, unknown>> }>(
          `${TASK1_URL}/escalations`
        ),
      ]);
      setIngestionStatus(st);
      setArticles(art.articles ?? []);
      setEscalations(esc.escalations ?? []);
      setExpertKnowledge(esc.expert_knowledge ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Knowledge Brain data");
    }
  }

  useEffect(() => {
    void refreshState();
  }, []);

  async function handleQuery(e: React.FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setQuerying(true);
    setError("");
    try {
      const resp = await apiJson<QueryResp>(`${TASK1_URL}/query`, {
        method: "POST",
        body: JSON.stringify({ question, retrieval_mode: mode, top_k: 5, auto_escalate: true }),
      });
      setResult(resp);
      await refreshState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Query failed");
    } finally {
      setQuerying(false);
    }
  }

  async function handleRunIngestion() {
    setCrawling(true);
    setError("");
    try {
      await apiJson(`${TASK1_URL}/ingestion/run`, {
        method: "POST",
        body: JSON.stringify({ limit: crawlLimit }),
      });
      await refreshState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingestion failed");
    } finally {
      setCrawling(false);
    }
  }

  async function handleResolveEscalation(escId: string) {
    if (!approvedAnswer.trim()) return;
    try {
      await apiJson(`${TASK1_URL}/escalations/${escId}/resolve`, {
        method: "POST",
        body: JSON.stringify({
          reviewer_name: reviewer,
          approved_answer: approvedAnswer,
          action: "resolve",
        }),
      });
      setResolveId(null);
      setApprovedAnswer("");
      await refreshState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resolution failed");
    }
  }

  const latestRun = (ingestionStatus?.latest_run as Record<string, unknown> | null) ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Knowledge Brain (Task 1)</h1>
          <p className="text-sm text-slate-600">
            Multimodal RAG over Brilliant Directories documentation with grounded citations & human escalation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="number"
            min={0}
            max={2000}
            value={crawlLimit}
            onChange={(e) => setCrawlLimit(Number(e.target.value))}
            className="w-20 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
            title="Article limit (0 = full sitemap)"
          />
          <button
            onClick={() => void handleRunIngestion()}
            disabled={crawling}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {crawling ? "Ingesting..." : "Run Sitemap Sync"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Ask Question Box */}
      <form onSubmit={handleQuery} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <label className="block text-sm font-medium text-slate-700">Ask the Knowledge Brain</label>
        <div className="mt-2 flex flex-wrap gap-2">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a Brilliant Directories documentation question..."
            className="min-w-[260px] flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none"
          />
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as "hybrid" | "semantic" | "keyword")}
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
          >
            <option value="hybrid">Hybrid (Vector + BM25 RRF)</option>
            <option value="semantic">Semantic Vector Only</option>
            <option value="keyword">BM25 Keyword Only</option>
          </select>
          <button
            type="submit"
            disabled={querying}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Search className="h-4 w-4" />
            {querying ? "Searching..." : "Query"}
          </button>
        </div>
        <div className="mt-2 flex flex-wrap gap-2 text-xs text-slate-500">
          <span>Try:</span>
          {[
            "How do I configure email forwarders?",
            "How do I import member categories via CSV?",
            "Does it support quantum blockchain ledger sync?",
          ].map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setQuestion(preset)}
              className="rounded-md bg-slate-100 px-2 py-1 hover:bg-slate-200"
            >
              {preset}
            </button>
          ))}
        </div>
      </form>

      {/* Answer & Citations */}
      {result && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              {result.answer_status === "insufficient_evidence" ? (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-800">
                  <AlertCircle className="h-3.5 w-3.5" /> Insufficient Evidence — Escalated
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-800">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Grounded Answer
                </span>
              )}
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-700">
                Mode: {result.ai_mode} · {result.model_used}
              </span>
            </div>
            <div className="text-xs text-slate-500">
              {result.confidence !== null && result.confidence !== undefined
                ? `Confidence: ${(result.confidence * 100).toFixed(0)}% · `
                : "Confidence: Uncalibrated/Abstained · "}
              {result.latency_ms} ms
            </div>
          </div>

          <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">{result.answer}</div>

          {result.escalation_id && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
              Human review task created: <span className="font-mono font-semibold">{result.escalation_id}</span> —{" "}
              {result.escalation_reason}
            </div>
          )}

          {result.citations.length > 0 && (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Source Citations</h3>
              <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                {result.citations.map((c, idx) => (
                  <a
                    key={idx}
                    href={c.url.startsWith("http") ? c.url : undefined}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-start justify-between rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs hover:border-indigo-300"
                  >
                    <div>
                      <div className="font-medium text-slate-900">{c.title}</div>
                      <div className="text-slate-500">
                        {c.section_heading} · score {c.score} ({c.source_type})
                      </div>
                    </div>
                    {c.url.startsWith("http") && <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-400" />}
                  </a>
                ))}
              </div>
            </div>
          )}

          {result.relevant_image_references.length > 0 && (
            <div>
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <ImageIcon className="h-3.5 w-3.5" /> Relevant Documentation Screenshots
              </h3>
              <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
                {result.relevant_image_references.map((img) => (
                  <div key={img.image_id} className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
                    <img
                      src={img.local_path ? `${TASK1_URL}/images/${img.image_id}` : img.image_url}
                      alt={img.alt_text || img.section_heading}
                      className="max-h-48 w-full object-contain bg-white p-2"
                    />
                    <div className="border-t border-slate-200 p-2 text-xs text-slate-600">
                      <div className="font-medium text-slate-800">{img.section_heading}</div>
                      <div>{img.alt_text || img.image_url}</div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Escalations & Knowledge Management */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Human Escalations ({escalations.length})</h2>
            <button onClick={() => void refreshState()} className="text-xs text-indigo-600 hover:underline">
              <RefreshCw className="inline h-3 w-3 mr-1" />Refresh
            </button>
          </div>
          <div className="mt-3 max-h-80 space-y-3 overflow-y-auto pr-1">
            {escalations.length === 0 ? (
              <p className="text-sm text-slate-500">No escalations yet. Unanswered queries appear here.</p>
            ) : (
              escalations.map((esc) => {
                const eid = String(esc.id);
                const status = String(esc.status);
                return (
                  <div key={eid} className="rounded-lg border border-slate-200 p-3 text-xs space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-slate-500">{eid}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 font-medium ${
                          status === "open" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800"
                        }`}
                      >
                        {status}
                      </span>
                    </div>
                    <div className="font-medium text-slate-900">{String(esc.question)}</div>
                    <div className="text-slate-500">{String(esc.escalation_reason)}</div>
                    {status === "open" && (
                      resolveId === eid ? (
                        <div className="space-y-2 pt-2 border-t border-slate-100">
                          <input
                            type="text"
                            value={reviewer}
                            onChange={(e) => setReviewer(e.target.value)}
                            placeholder="Reviewer name"
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <textarea
                            rows={2}
                            value={approvedAnswer}
                            onChange={(e) => setApprovedAnswer(e.target.value)}
                            placeholder="Enter verified expert response..."
                            className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                          />
                          <div className="flex gap-2">
                            <button
                              onClick={() => void handleResolveEscalation(eid)}
                              className="rounded bg-emerald-600 px-2.5 py-1 text-white hover:bg-emerald-700"
                            >
                              Save Expert Answer
                            </button>
                            <button
                              onClick={() => setResolveId(null)}
                              className="rounded bg-slate-200 px-2.5 py-1 text-slate-700"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <button
                          onClick={() => setResolveId(eid)}
                          className="rounded bg-indigo-50 px-2.5 py-1 font-medium text-indigo-700 hover:bg-indigo-100"
                        >
                          Resolve & Add Versioned Knowledge
                        </button>
                      )
                    )}
                  </div>
                );
              })
            )}
          </div>
          {expertKnowledge.length > 0 && (
            <div className="mt-4 border-t border-slate-100 pt-3">
              <div className="text-xs font-semibold text-slate-600">
                Approved Expert Knowledge Records ({expertKnowledge.length})
              </div>
              <div className="mt-1.5 space-y-1 text-xs text-slate-600">
                {expertKnowledge.slice(0, 3).map((ek) => (
                  <div key={String(ek.id)} className="truncate">
                    • v{String(ek.version)} ({String(ek.reviewer_name)}): {String(ek.question)}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">
              Indexed Articles ({String(ingestionStatus?.articles_active ?? articles.length)})
            </h2>
            {latestRun && (
              <span className="text-xs text-slate-500">
                Last sync: +{String(latestRun.new_count)} / ~{String(latestRun.updated_count)} / -{String(latestRun.removed_count)} / !{String(latestRun.failed_count)}
              </span>
            )}
          </div>
          <div className="mt-3 max-h-80 divide-y divide-slate-100 overflow-y-auto">
            {articles.length === 0 ? (
              <p className="text-sm text-slate-500">No articles indexed yet. Click "Run Sitemap Sync" above.</p>
            ) : (
              articles.map((a) => (
                <div key={String(a.id)} className="py-2 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <a
                      href={String(a.url)}
                      target="_blank"
                      rel="noreferrer"
                      className="font-medium text-indigo-700 hover:underline truncate"
                    >
                      {String(a.title)}
                    </a>
                    <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">
                      v{String(a.version)} · {String(a.image_count)} imgs
                    </span>
                  </div>
                  <div className="text-slate-500 truncate">{String(a.section_category || a.url)}</div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
