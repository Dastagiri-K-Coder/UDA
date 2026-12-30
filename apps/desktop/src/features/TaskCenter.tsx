import { useUdaStore } from "../stores/udaStore";

export function TaskCenter() {
  const { tasks, cancelTask } = useUdaStore();

  return (
    <div className="space-y-4">
      <h2 className="text-base font-semibold">Task Execution Monitor ({tasks.length})</h2>
      {tasks.map((t) => (
        <div key={t.task_id} className="space-y-2 rounded-xl border border-slate-800 bg-slate-900 p-4 text-sm">
          <div className="flex items-center justify-between">
            <div>
              <span className="font-mono text-xs text-indigo-300">{t.task_id}</span>{" "}
              <span className="font-medium">{t.target_relative_path}</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-xs uppercase">
                {t.status}
              </span>
              {t.status !== "committed" && t.status !== "cancelled" && (
                <button
                  onClick={() => void cancelTask(t.task_id)}
                  className="rounded border border-rose-800 px-2 py-0.5 text-xs text-rose-300"
                >
                  Cancel
                </button>
              )}
            </div>
          </div>
          <p className="text-xs text-slate-400">{t.instruction}</p>
          {t.verification && (
            <div className="text-xs text-emerald-400">
              Verification: {t.verification.checks.join(" · ")}
            </div>
          )}
          {t.conflict_relative_path && (
            <div className="text-xs text-amber-300">
              Conflict saved to sibling file: {t.conflict_relative_path}
            </div>
          )}
          {t.error && <div className="text-xs text-rose-400">Error: {t.error}</div>}
        </div>
      ))}
    </div>
  );
}
