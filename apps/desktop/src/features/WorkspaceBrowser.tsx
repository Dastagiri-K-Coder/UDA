import { useState } from "react";
import { useUdaStore } from "../stores/udaStore";
import type { AutonomyLevel, PrivacyMode } from "../types/uda";

export function WorkspaceBrowser() {
  const {
    documents,
    searchHits,
    autonomyLevel,
    privacyMode,
    reindex,
    search,
    setAutonomyLevel,
    setPrivacyMode,
    setSelectedTarget,
    setTab,
  } = useUdaStore();
  const [query, setQuery] = useState("");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex flex-wrap items-center gap-4">
          <label className="text-xs text-slate-400">
            Autonomy Level
            <select
              value={autonomyLevel}
              onChange={(e) => void setAutonomyLevel(e.target.value as AutonomyLevel)}
              className="ml-2 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              <option value="l0_read_only">L0 · Read-only</option>
              <option value="l1_propose">L1 · Propose (Diff + Approve)</option>
              <option value="l2_autonomous_edit">L2 · Autonomous Edit</option>
              <option value="l3_autonomous_file_ops">L3 · Autonomous File Ops</option>
            </select>
          </label>
          <label className="text-xs text-slate-400">
            Privacy Mode
            <select
              value={privacyMode}
              onChange={(e) => void setPrivacyMode(e.target.value as PrivacyMode)}
              className="ml-2 rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
            >
              <option value="local_first">Local First</option>
              <option value="offline_only">Offline Only</option>
              <option value="hybrid">Hybrid (Explicit Approval)</option>
            </select>
          </label>
        </div>
        <button
          onClick={() => void reindex()}
          className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500"
        >
          Re-index Workspace
        </button>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void search(query);
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search indexed workspace documents (FTS5)..."
          className="flex-1 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-sm text-slate-100"
        />
        <button
          type="submit"
          className="rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-sm hover:bg-slate-700"
        >
          Search
        </button>
      </form>

      {searchHits.length > 0 && (
        <div className="space-y-2 rounded-xl border border-slate-800 bg-slate-900 p-4">
          <h3 className="text-sm font-semibold text-indigo-300">Search Results</h3>
          {searchHits.map((hit) => (
            <div key={hit.chunk_id} className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm">
              <div className="font-medium text-slate-200">
                {hit.relative_path}{" "}
                <span className="text-xs text-slate-400">
                  {hit.section ? `· ${hit.section}` : ""}{" "}
                  {hit.page_number ? `· Page ${hit.page_number}` : ""}{" "}
                  {hit.para_id ? `· ${hit.para_id}` : ""}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-400">{hit.snippet}</p>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-xl border border-slate-800 bg-slate-900">
        <div className="border-b border-slate-800 px-4 py-3 text-sm font-semibold">
          Indexed Workspace Documents ({documents.length})
        </div>
        <div className="divide-y divide-slate-800">
          {documents.map((doc) => (
            <div key={doc.id} className="flex items-center justify-between px-4 py-3 text-sm">
              <div>
                <div className="font-medium text-slate-100">{doc.relative_path}</div>
                <div className="text-xs text-slate-400">
                  {doc.extension} · {doc.size_bytes} bytes · sha256:{doc.sha256.slice(0, 12)}
                </div>
              </div>
              {doc.extension === ".docx" && (
                <button
                  onClick={() => {
                    setSelectedTarget(doc.relative_path);
                    setTab("chat");
                  }}
                  className="rounded-md border border-indigo-700 px-3 py-1 text-xs text-indigo-300 hover:bg-indigo-950"
                >
                  Edit with Agent
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
