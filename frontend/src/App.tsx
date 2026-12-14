import { Component, ErrorInfo, ReactNode, useEffect, useState } from "react";
import { LayoutDashboard, BookOpen, Mail, FileText, BarChart3, Cpu } from "lucide-react";
import { apiJson, BACKENDS_CONFIGURED, TASK1_URL } from "./api";
import { OverviewPage } from "./pages/OverviewPage";
import { KnowledgeBrainPage } from "./pages/KnowledgeBrainPage";
import { InboxAgentPage } from "./pages/InboxAgentPage";
import { MeetingScopePage } from "./pages/MeetingScopePage";
import { EvaluationPage } from "./pages/EvaluationPage";

type TabId = "overview" | "knowledge" | "inbox" | "meeting" | "evaluation";

class PageErrorBoundary extends Component<
  { children: ReactNode; resetKey: string },
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("UI ErrorBoundary caught:", error, info);
  }

  render() {
    if (this.state.error) {
      return (
        <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-900">
          <h2 className="font-semibold text-base">Unable to render this view</h2>
          <p className="mt-1">{this.state.error.message}</p>
        </div>
      );
    }
    return this.props.children;
  }
}

export function App() {
  const [tab, setTab] = useState<TabId>("overview");
  const [aiMode, setAiMode] = useState<string>("checking");

  useEffect(() => {
    if (!TASK1_URL) {
      setAiMode("unconfigured");
      return;
    }
    apiJson<{ ai_mode: string }>(`${TASK1_URL}/health`)
      .then((h) => setAiMode(h.ai_mode ?? "unknown"))
      .catch(() => setAiMode("offline"));
  }, []);

  const navItems: Array<{ id: TabId; label: string; icon: React.ComponentType<{ className?: string }> }> = [
    { id: "overview", label: "Dashboard", icon: LayoutDashboard },
    { id: "knowledge", label: "Knowledge Brain", icon: BookOpen },
    { id: "inbox", label: "Inbox Agent", icon: Mail },
    { id: "meeting", label: "Meeting to Scope", icon: FileText },
    { id: "evaluation", label: "Evaluation", icon: BarChart3 },
  ];

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-slate-50">
      {/* Sidebar */}
      <aside className="w-full md:w-64 shrink-0 border-b md:border-b-0 md:border-r border-slate-200 bg-white">
        <div className="flex items-center gap-2.5 border-b border-slate-100 px-5 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white">
            <Cpu className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-bold text-slate-900">AI Tech Consultant</div>
            <div className="text-[11px] text-slate-500">Claude Capstone Platform</div>
          </div>
        </div>
        <nav className="flex md:flex-col gap-1 overflow-x-auto p-3">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium whitespace-nowrap transition ${
                  active
                    ? "bg-indigo-50 text-indigo-700"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {item.label}
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {!BACKENDS_CONFIGURED && (
          <div className="border-b border-blue-200 bg-blue-50 px-6 py-2.5 text-xs text-blue-900">
            <strong>Backend Services Not Configured for Cloud Host:</strong> Set{" "}
            <code>VITE_TASK1_URL</code>, <code>VITE_TASK2_URL</code>, and <code>VITE_TASK3_URL</code> in Netlify Site
            Environment Variables to connect your deployed APIs, or run locally via <code>npm run dev</code>.
          </div>
        )}
        {aiMode === "mock" && (
          <div className="border-b border-amber-200 bg-amber-50 px-6 py-2 text-xs text-amber-900">
            <strong>Development Mock AI Mode Active:</strong> <code>ANTHROPIC_API_KEY</code> is not configured.
            Simulated responses are clearly labeled and never presented as live Claude outputs. Add your key in{" "}
            <code>.env</code> for live Claude execution.
          </div>
        )}
        <main className="flex-1 p-5 md:p-8 max-w-7xl w-full mx-auto">
          <PageErrorBoundary resetKey={tab}>
            {tab === "overview" && <OverviewPage onNavigate={setTab} />}
            {tab === "knowledge" && <KnowledgeBrainPage />}
            {tab === "inbox" && <InboxAgentPage />}
            {tab === "meeting" && <MeetingScopePage />}
            {tab === "evaluation" && <EvaluationPage />}
          </PageErrorBoundary>
        </main>
      </div>
    </div>
  );
}

export default App;
