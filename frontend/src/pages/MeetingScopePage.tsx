import { useEffect, useState } from "react";
import { Play, CheckCircle2, XCircle, GitCompare, Send, Upload, Layers } from "lucide-react";
import { apiJson, TASK3_URL } from "../api";

interface ProjectSummary {
  id: string;
  name: string;
  client_name: string;
  approved_version: number;
  versions: Array<{
    id: string;
    version_number: number;
    approval_status: string;
    reviewer_name: string;
  }>;
}

interface ProjectDetail {
  project: { id: string; name: string; client_name: string; approved_version: number };
  meetings: Array<{
    id: string;
    meeting_label: string;
    title: string;
    is_followup: number;
    processing_status: string;
    agent_trace: Array<Record<string, unknown>>;
  }>;
  versions: Array<{
    id: string;
    version_number: number;
    approval_status: string;
    reviewer_name: string;
    reviewer_notes: string;
    approved_at: string;
    ai_mode: string;
    model_used: string;
    scope: {
      project_objectives: string[];
      confirmed_requirements: Array<{
        id: string;
        title: string;
        description: string;
        origin_type: string;
        status: string;
        priority: string;
        feasibility_classification: string;
        existing_product_solution: string;
        source_passage: string;
      }>;
      out_of_scope_items: string[];
      assumptions: string[];
      open_questions: string[];
      risks: string[];
    };
    estimates: {
      tasks: Array<{
        task_id: string;
        requirement_id: string;
        phase: string;
        title: string;
        low_hours: number;
        likely_hours: number;
        high_hours: number;
        uncertainty: string;
      }>;
      total_low_hours: number;
      total_likely_hours: number;
      total_high_hours: number;
    };
    proposal: {
      executive_summary: string;
      client_problem: string;
      proposed_solution: string;
      timeline_and_milestones: string[];
      estimated_effort_summary: string;
      pricing_assumptions: string[];
      approval_and_next_steps: string[];
    };
    change_report: {
      baseline_version?: number;
      revised_version?: number;
      added_requirements?: Array<{ id: string; title: string }>;
      modified_requirements?: Array<{ id: string; title: string; previous_description: string; new_description: string }>;
      removed_requirements?: Array<{ id: string; title: string }>;
      out_of_scope_requests?: Array<{ id: string; title: string; reason: string }>;
      unresolved_conflicts?: string[];
      timeline_change?: string;
      hours_delta_likely?: number;
      summary?: string;
    };
  }>;
}

export function MeetingScopePage() {
  const [samples, setSamples] = useState<Array<{ filename: string; content: string }>>([]);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [selectedProjId, setSelectedProjId] = useState("");
  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [activeTab, setActiveTab] = useState<"requirements" | "estimates" | "proposal" | "compare">("requirements");

  // Transcript form state
  const [linkProjectId, setLinkProjectId] = useState("");
  const [projectName, setProjectName] = useState("IndustrialPartsDir Search & Mobile Upgrade");
  const [clientName, setClientName] = useState("IndustrialPartsDir");
  const [meetingLabel, setMeetingLabel] = useState("Meeting A");
  const [title, setTitle] = useState("Website Search, Filters & Mobile Discovery");
  const [isFollowup, setIsFollowup] = useState(false);
  const [transcript, setTranscript] = useState("");

  const [reviewerName, setReviewerName] = useState("Priya Sharma (Lead Architect)");
  const [reviewerNotes, setReviewerNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadProjects(selectId?: string) {
    try {
      const [sampRes, projRes] = await Promise.all([
        apiJson<{ transcripts: Array<{ filename: string; content: string }> }>(`${TASK3_URL}/sample-transcripts`),
        apiJson<{ projects: ProjectSummary[] }>(`${TASK3_URL}/projects`),
      ]);
      const sampleList = sampRes.transcripts ?? [];
      const projectList = projRes.projects ?? [];
      setSamples(sampleList);
      setProjects(projectList);
      if (!transcript && sampleList[0]) {
        setTranscript(sampleList[0].content);
      }
      const targetId = selectId ?? (selectedProjId || projectList[0]?.id || "");
      if (targetId) {
        setSelectedProjId(targetId);
        const det = await apiJson<ProjectDetail>(`${TASK3_URL}/projects/${targetId}`);
        setDetail(det);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed loading Meeting to Scope");
    }
  }

  useEffect(() => {
    void loadProjects();
  }, []);

  async function selectProject(id: string) {
    setSelectedProjId(id);
    setError("");
    const det = await apiJson<ProjectDetail>(`${TASK3_URL}/projects/${id}`);
    setDetail(det);
  }

  function applySample(filename: string) {
    const found = samples.find((s) => s.filename === filename);
    if (!found) return;
    setTranscript(found.content);
    if (filename.includes("meeting_a")) {
      setLinkProjectId("");
      setIsFollowup(false);
      setMeetingLabel("Meeting A");
      setProjectName("IndustrialPartsDir Search & Mobile Upgrade");
      setClientName("IndustrialPartsDir");
      setTitle("Website Search, Filters & Mobile Discovery");
    } else if (filename.includes("meeting_b")) {
      setLinkProjectId("");
      setIsFollowup(false);
      setMeetingLabel("Meeting B");
      setProjectName("ArtisanCraft E-Commerce & Stripe");
      setClientName("ArtisanCraft Market");
      setTitle("Checkout, Order Notifications & Payments");
    } else if (filename.includes("meeting_c")) {
      setIsFollowup(true);
      setMeetingLabel("Meeting C");
      setTitle("Follow-up Revisions & Timeline Change");
      if (projects[0]) {
        setLinkProjectId(projects[0].id);
      }
    }
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setTranscript(text);
  }

  async function handleProcessMeeting(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await apiJson<{ project_id: string; version_number: number }>(`${TASK3_URL}/meetings/process`, {
        method: "POST",
        body: JSON.stringify({
          project_id: linkProjectId || null,
          project_name: projectName,
          client_name: clientName,
          meeting_label: meetingLabel,
          title,
          is_followup: isFollowup,
          raw_transcript: transcript,
        }),
      });
      setNotice(`Processed ${meetingLabel} -> Scope v${res.version_number} (pending human approval).`);
      await loadProjects(res.project_id);
      if (isFollowup) setActiveTab("compare");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Meeting processing failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleApprove(versionId: string, decision: "approved" | "rejected") {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiJson(`${TASK3_URL}/scope-versions/${versionId}/approve`, {
        method: "POST",
        body: JSON.stringify({ reviewer_name: reviewerName, decision, notes: reviewerNotes }),
      });
      setNotice(`Scope version ${decision} by ${reviewerName}.`);
      await loadProjects(selectedProjId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSendProposal(versionId: string) {
    setError("");
    setNotice("");
    try {
      const res = await apiJson<{ notice: string }>(`${TASK3_URL}/scope-versions/${versionId}/send`, {
        method: "POST",
      });
      setNotice(res.notice);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cannot send proposal");
    }
  }

  const latestVersion = detail?.versions[detail.versions.length - 1] ?? null;
  const baselineVersion = detail?.versions.find((v) => v.approval_status === "approved") ?? detail?.versions[0] ?? null;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">Meeting to Scope (Task 3)</h1>
        <p className="text-sm text-slate-600">
          5-agent pipeline converting transcripts into feasibility-checked Scopes, 7-phase Estimates, Client Proposals, and Follow-Up Diffs.
        </p>
      </div>

      {error && <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-sm text-rose-800">{error}</div>}
      {notice && <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800">{notice}</div>}

      {/* Transcript Input & Sample Loader */}
      <form onSubmit={handleProcessMeeting} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-slate-900">Process Client Meeting Transcript</h2>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-500">Load Sample:</span>
            {samples.map((s) => (
              <button
                key={s.filename}
                type="button"
                onClick={() => applySample(s.filename)}
                className="rounded-md bg-slate-100 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-200"
              >
                {s.filename.replace(".txt", "")}
              </button>
            ))}
            <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-300 px-2.5 py-1 hover:bg-slate-50">
              <Upload className="h-3.5 w-3.5" /> Upload .txt
              <input type="file" accept=".txt,.md" onChange={handleFileUpload} className="hidden" />
            </label>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          <div>
            <label className="block font-medium text-slate-600">Link to Existing Project (for Follow-up)</label>
            <select
              value={linkProjectId}
              onChange={(e) => {
                setLinkProjectId(e.target.value);
                setIsFollowup(Boolean(e.target.value));
              }}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
            >
              <option value="">-- Create New Project --</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} (approved v{p.approved_version})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block font-medium text-slate-600">Project Name</label>
            <input
              type="text"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              disabled={Boolean(linkProjectId)}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5 disabled:bg-slate-100"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-600">Meeting Label & Title</label>
            <div className="mt-1 flex gap-1.5">
              <input
                type="text"
                value={meetingLabel}
                onChange={(e) => setMeetingLabel(e.target.value)}
                className="w-24 rounded-lg border border-slate-300 px-2 py-1.5"
              />
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="flex-1 rounded-lg border border-slate-300 px-2 py-1.5"
              />
            </div>
          </div>
          <div className="flex items-end justify-between gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 pb-2">
              <input
                type="checkbox"
                checked={isFollowup}
                onChange={(e) => setIsFollowup(e.target.checked)}
              />
              Follow-up Meeting
            </label>
            <button
              type="submit"
              disabled={busy || !transcript.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" /> {busy ? "Running 5 Agents..." : "Run Multi-Agent Pipeline"}
            </button>
          </div>
        </div>

        <textarea
          rows={5}
          value={transcript}
          onChange={(e) => setTranscript(e.target.value)}
          placeholder="Paste client meeting transcript here..."
          className="w-full rounded-lg border border-slate-300 p-3 font-mono text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
        />
      </form>

      {/* Project History & Results */}
      {projects.length > 0 && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-indigo-600" />
              <span className="text-sm font-semibold text-slate-800">Project Workspace:</span>
              <select
                value={selectedProjId}
                onChange={(e) => void selectProject(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium"
              >
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} — {p.versions.length} version(s), approved v{p.approved_version}
                  </option>
                ))}
              </select>
            </div>
            {latestVersion && (
              <div className="flex items-center gap-2 text-xs">
                <span className="rounded-full bg-slate-100 px-2.5 py-1 font-medium text-slate-700">
                  v{latestVersion.version_number} · {latestVersion.ai_mode} mode
                </span>
                <span
                  className={`rounded-full px-2.5 py-1 font-semibold ${
                    latestVersion.approval_status === "approved"
                      ? "bg-emerald-100 text-emerald-800"
                      : latestVersion.approval_status === "rejected"
                      ? "bg-rose-100 text-rose-800"
                      : "bg-amber-100 text-amber-800"
                  }`}
                >
                  {latestVersion.approval_status}
                </span>
              </div>
            )}
          </div>

          {/* Agent Execution Trace */}
          {detail?.meetings.length ? (
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Meeting History & Agent Execution Status
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                {detail.meetings.map((m) => (
                  <div key={m.id} className="rounded-lg border border-slate-100 bg-slate-50 p-3 text-xs">
                    <div className="flex items-center justify-between font-semibold text-slate-900">
                      <span>{m.meeting_label}: {m.title}</span>
                      <span className="text-emerald-700">{m.processing_status}</span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {m.agent_trace.map((tr, idx) => (
                        <span key={idx} className="rounded bg-white border border-slate-200 px-1.5 py-0.5 text-[11px] text-slate-600">
                          {String(tr.agent)}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          {latestVersion && (
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
              {/* Tabs */}
              <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-3">
                {[
                  { id: "requirements", label: `Requirements & Feasibility (${latestVersion.scope.confirmed_requirements.length})` },
                  { id: "estimates", label: `Estimates (${latestVersion.estimates.total_likely_hours} hrs)` },
                  { id: "proposal", label: "Scope & Client Proposal" },
                  { id: "compare", label: "Follow-Up Comparison" },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveTab(t.id as typeof activeTab)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                      activeTab === t.id ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              {activeTab === "requirements" && (
                <div className="space-y-3">
                  {latestVersion.scope.confirmed_requirements.map((r) => (
                    <div key={r.id} className="rounded-lg border border-slate-200 p-3.5 text-xs space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold text-sm text-slate-900">
                          {r.id}: {r.title}
                        </span>
                        <div className="flex gap-1.5">
                          <span className="rounded bg-slate-100 px-2 py-0.5">{r.origin_type}</span>
                          <span className="rounded bg-indigo-50 px-2 py-0.5 text-indigo-700 font-medium">
                            {r.feasibility_classification}
                          </span>
                          <span className="rounded bg-amber-50 px-2 py-0.5 text-amber-800">{r.priority}</span>
                        </div>
                      </div>
                      <p className="text-slate-700">{r.description}</p>
                      <p className="text-slate-600">
                        <strong>Product Feasibility (via Task 1 KB):</strong> {r.existing_product_solution}
                      </p>
                      <p className="text-[11px] text-slate-400 italic">Source: {r.source_passage}</p>
                    </div>
                  ))}
                </div>
              )}

              {activeTab === "estimates" && (
                <div className="space-y-3">
                  <div className="grid grid-cols-3 gap-3 text-center">
                    <div className="rounded-lg bg-slate-50 p-3">
                      <div className="text-xs text-slate-500">Low Total</div>
                      <div className="text-xl font-bold text-slate-800">{latestVersion.estimates.total_low_hours} hrs</div>
                    </div>
                    <div className="rounded-lg bg-indigo-50 p-3">
                      <div className="text-xs text-indigo-600 font-medium">Most Likely Total</div>
                      <div className="text-xl font-bold text-indigo-800">{latestVersion.estimates.total_likely_hours} hrs</div>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-3">
                      <div className="text-xs text-slate-500">High Total</div>
                      <div className="text-xl font-bold text-slate-800">{latestVersion.estimates.total_high_hours} hrs</div>
                    </div>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-slate-200 text-slate-500">
                        <tr>
                          <th className="py-2 pr-3">Task</th>
                          <th className="py-2 pr-3">Req</th>
                          <th className="py-2 pr-3">Phase</th>
                          <th className="py-2 pr-3">Low / Likely / High</th>
                          <th className="py-2">Uncertainty</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {latestVersion.estimates.tasks.map((t) => (
                          <tr key={t.task_id}>
                            <td className="py-2 pr-3 font-medium text-slate-800">{t.title}</td>
                            <td className="py-2 pr-3 font-mono text-slate-500">{t.requirement_id}</td>
                            <td className="py-2 pr-3 text-slate-600">{t.phase}</td>
                            <td className="py-2 pr-3 font-mono">
                              {t.low_hours} / <strong>{t.likely_hours}</strong> / {t.high_hours}h
                            </td>
                            <td className="py-2">{t.uncertainty}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {activeTab === "proposal" && (
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 text-xs">
                  <div className="space-y-3 rounded-lg bg-slate-50 p-4">
                    <h3 className="text-sm font-semibold text-slate-900">Scope of Work Preview</h3>
                    <div>
                      <strong>Objectives:</strong>
                      <ul className="list-disc pl-4 mt-1 space-y-0.5 text-slate-700">
                        {latestVersion.scope.project_objectives.map((o, i) => <li key={i}>{o}</li>)}
                      </ul>
                    </div>
                    <div>
                      <strong>Out of Scope:</strong>
                      <ul className="list-disc pl-4 mt-1 space-y-0.5 text-rose-700">
                        {latestVersion.scope.out_of_scope_items.map((o, i) => <li key={i}>{o}</li>)}
                      </ul>
                    </div>
                    <div>
                      <strong>Assumptions & Open Questions:</strong>
                      <ul className="list-disc pl-4 mt-1 space-y-0.5 text-amber-800">
                        {[...latestVersion.scope.assumptions, ...latestVersion.scope.open_questions].map((o, i) => (
                          <li key={i}>{o}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  <div className="space-y-3 rounded-lg bg-slate-50 p-4">
                    <h3 className="text-sm font-semibold text-slate-900">Client Proposal Preview</h3>
                    <p className="text-slate-700"><strong>Executive Summary:</strong> {latestVersion.proposal.executive_summary}</p>
                    <p className="text-slate-700"><strong>Estimated Effort:</strong> {latestVersion.proposal.estimated_effort_summary}</p>
                    <div>
                      <strong>Timeline & Milestones:</strong>
                      <ul className="list-disc pl-4 mt-1 space-y-0.5 text-slate-700">
                        {latestVersion.proposal.timeline_and_milestones.map((m, i) => <li key={i}>{m}</li>)}
                      </ul>
                    </div>
                    <div>
                      <strong>Next Steps:</strong>
                      <ul className="list-disc pl-4 mt-1 space-y-0.5 text-slate-700">
                        {latestVersion.proposal.approval_and_next_steps.map((s, i) => <li key={i}>{s}</li>)}
                      </ul>
                    </div>
                  </div>
                </div>
              )}

              {activeTab === "compare" && (
                <div className="space-y-4 text-xs">
                  {latestVersion.change_report?.summary ? (
                    <>
                      <div className="rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-indigo-900">
                        <div className="flex items-center gap-1.5 font-semibold text-sm">
                          <GitCompare className="h-4 w-4" /> {latestVersion.change_report.summary}
                        </div>
                        <div className="mt-1">
                          Hours Delta (Likely):{" "}
                          <strong>
                            {(latestVersion.change_report.hours_delta_likely ?? 0) >= 0 ? "+" : ""}
                            {latestVersion.change_report.hours_delta_likely} hrs
                          </strong>
                          {latestVersion.change_report.timeline_change && (
                            <span> · {latestVersion.change_report.timeline_change}</span>
                          )}
                        </div>
                      </div>

                      {/* Side-by-Side Comparison */}
                      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                        <div className="rounded-lg border border-slate-200 p-3">
                          <div className="font-semibold text-slate-800 mb-2">
                            Approved Baseline (v{baselineVersion?.version_number ?? 1}) —{" "}
                            {baselineVersion?.estimates.total_likely_hours} hrs
                          </div>
                          <ul className="space-y-1.5">
                            {baselineVersion?.scope.confirmed_requirements.map((r) => (
                              <li key={r.id} className="rounded bg-slate-50 p-2">
                                <strong>{r.id}</strong>: {r.title}
                              </li>
                            ))}
                          </ul>
                        </div>

                        <div className="rounded-lg border border-indigo-200 p-3">
                          <div className="font-semibold text-indigo-900 mb-2">
                            Revised Scope (v{latestVersion.version_number}) —{" "}
                            {latestVersion.estimates.total_likely_hours} hrs
                          </div>
                          <div className="space-y-1.5">
                            {latestVersion.change_report.added_requirements?.map((a) => (
                              <div key={a.id} className="rounded bg-emerald-50 p-2 text-emerald-900">
                                <strong>+ ADDED {a.id}:</strong> {a.title}
                              </div>
                            ))}
                            {latestVersion.change_report.modified_requirements?.map((m) => (
                              <div key={m.id} className="rounded bg-amber-50 p-2 text-amber-900">
                                <strong>~ MODIFIED {m.id}:</strong> {m.title}
                              </div>
                            ))}
                            {latestVersion.change_report.removed_requirements?.map((r) => (
                              <div key={r.id} className="rounded bg-rose-50 p-2 text-rose-900 line-through">
                                <strong>- REMOVED {r.id}:</strong> {r.title}
                              </div>
                            ))}
                            {latestVersion.change_report.out_of_scope_requests?.map((o) => (
                              <div key={o.id} className="rounded bg-purple-50 p-2 text-purple-900">
                                <strong>! OUT OF SCOPE {o.id}:</strong> {o.title}
                              </div>
                            ))}
                          </div>
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="rounded-lg bg-slate-50 p-4 text-slate-600">
                      This is a baseline version. Approve this version, then process a follow-up transcript (e.g. Meeting C) linked to this project to see side-by-side scope changes.
                    </div>
                  )}
                </div>
              )}

              {/* Human Approval Gate */}
              <div className="border-t border-slate-200 pt-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <input
                    type="text"
                    value={reviewerName}
                    onChange={(e) => setReviewerName(e.target.value)}
                    placeholder="Reviewer name"
                    className="rounded-lg border border-slate-300 px-2.5 py-1.5"
                  />
                  <input
                    type="text"
                    value={reviewerNotes}
                    onChange={(e) => setReviewerNotes(e.target.value)}
                    placeholder="Review notes..."
                    className="w-56 rounded-lg border border-slate-300 px-2.5 py-1.5"
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => void handleApprove(latestVersion.id, "approved")}
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-xs font-medium text-white hover:bg-emerald-700"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" /> Approve Baseline/Revision
                  </button>
                  <button
                    onClick={() => void handleApprove(latestVersion.id, "rejected")}
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3 py-2 text-xs font-medium text-white hover:bg-rose-700"
                  >
                    <XCircle className="h-3.5 w-3.5" /> Reject
                  </button>
                  <button
                    onClick={() => void handleSendProposal(latestVersion.id)}
                    disabled={latestVersion.approval_status !== "approved"}
                    title={latestVersion.approval_status !== "approved" ? "Approval mandatory before sending" : ""}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
                  >
                    <Send className="h-3.5 w-3.5" /> Send Proposal (Simulated)
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
