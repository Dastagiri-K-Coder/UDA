import { useUdaStore } from "../stores/udaStore";

export function HistoryRollback() {
  const { snapshots, auditLogs, rollback } = useUdaStore();

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <h2 className="mb-3 text-sm font-semibold">Snapshots &amp; Rollback ({snapshots.length})</h2>
        <div className="space-y-2">
          {snapshots.map((s) => (
            <div key={s.id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
              <div>
                <div className="font-medium text-slate-200">{s.target_relative_path}</div>
                <div className="text-slate-400">
                  {s.id} · sha256:{s.sha256.slice(0, 12)}
                </div>
              </div>
              <button
                onClick={() => void rollback(s.id)}
                className="rounded-md border border-amber-700 px-2.5 py-1 text-amber-300 hover:bg-amber-950"
              >
                Restore Byte-Exact
              </button>
            </div>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
        <h2 className="mb-3 text-sm font-semibold">Audit Log ({auditLogs.length})</h2>
        <div className="space-y-2">
          {auditLogs.map((a) => (
            <div key={a.id} className="rounded-lg border border-slate-800 bg-slate-950 p-2.5 text-xs">
              <div className="flex justify-between">
                <span className="font-medium text-slate-200">{a.action}</span>
                <span className={a.status === "ok" ? "text-emerald-400" : "text-rose-400"}>
                  {a.status}
                </span>
              </div>
              {a.target_path && <div className="text-slate-400">{a.target_path}</div>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
