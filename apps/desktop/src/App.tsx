import { useEffect } from "react";
import { PrerequisiteBanner } from "./components/PrerequisiteBanner";
import { AgentChat } from "./features/AgentChat";
import { HistoryRollback } from "./features/HistoryRollback";
import { TaskCenter } from "./features/TaskCenter";
import { WorkspaceBrowser } from "./features/WorkspaceBrowser";
import { useUdaStore, type ActiveTab } from "./stores/udaStore";

const TABS: Array<{ id: ActiveTab; label: string }> = [
  { id: "workspace", label: "Workspace Browser" },
  { id: "chat", label: "Agent Chat" },
  { id: "tasks", label: "Task Center" },
  { id: "history", label: "History / Rollback" },
];

export function App() {
  const { activeTab, setTab, connected, error, prerequisites, refreshAll } = useUdaStore();

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="flex items-center justify-between border-b border-slate-800 px-6 py-4">
        <div>
          <h1 className="text-lg font-bold tracking-tight">UDA — Universal Document Agent</h1>
          <p className="text-xs text-slate-400">Local-first · Rust commit broker · Deterministic verification</p>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span
            className={`rounded-full px-2.5 py-1 font-medium ${
              connected ? "bg-emerald-950 text-emerald-300" : "bg-rose-950 text-rose-300"
            }`}
          >
            {connected ? "Backend Connected" : "Backend Offline"}
          </span>
        </div>
      </header>

      <PrerequisiteBanner prereqs={prerequisites} />

      {error && (
        <div className="bg-rose-950/60 px-6 py-2 text-xs text-rose-200">
          Backend notice: {error}
        </div>
      )}

      <nav className="flex gap-2 border-b border-slate-800 px-6 py-2">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
              activeTab === t.id
                ? "bg-indigo-600 text-white"
                : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <main className="mx-auto max-w-6xl p-6">
        {activeTab === "workspace" && <WorkspaceBrowser />}
        {activeTab === "chat" && <AgentChat />}
        {activeTab === "tasks" && <TaskCenter />}
        {activeTab === "history" && <HistoryRollback />}
      </main>
    </div>
  );
}
export default App;
