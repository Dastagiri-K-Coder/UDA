import { useState } from "react";
import { useUdaStore } from "../stores/udaStore";

export function AgentChat() {
  const { documents, selectedTarget, setSelectedTarget, tasks, submitTask, approveTask, cancelTask } =
    useUdaStore();
  const [instruction, setInstruction] = useState("");
  const docxDocs = documents.filter((d) => d.extension === ".docx");
  const pendingApproval = tasks.filter((t) => t.status === "awaiting_approval");

  return (
    <div className="space-y-6">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (selectedTarget && instruction.trim()) {
            void submitTask(instruction.trim(), selectedTarget);
            setInstruction("");
          }
        }}
        className="space-y-3 rounded-xl border border-slate-800 bg-slate-900 p-4"
      >
        <div className="text-sm font-semibold">Instruct Document Agent</div>
        <select
          value={selectedTarget}
          onChange={(e) => setSelectedTarget(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
        >
          <option value="">Select target DOCX document...</option>
          {docxDocs.map((d) => (
            <option key={d.id} value={d.relative_path}>
              {d.relative_path}
            </option>
          ))}
        </select>
        <textarea
          rows={3}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
          placeholder="e.g., Add an Implementation Risks section after Findings formatted like the rest."
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
        />
        <button
          type="submit"
          disabled={!selectedTarget || !instruction.trim()}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
        >
          Plan &amp; Stage Edit
        </button>
      </form>

      {pendingApproval.map((task) => (
        <div key={task.task_id} className="space-y-3 rounded-xl border border-amber-700/60 bg-slate-900 p-4">
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold text-amber-300">
                L1 Approval Required · {task.target_relative_path}
              </div>
              <div className="text-xs text-slate-400">{task.instruction}</div>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => void approveTask(task.task_id)}
                className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
              >
                Approve &amp; Commit
              </button>
              <button
                onClick={() => void cancelTask(task.task_id)}
                className="rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
              >
                Reject
              </button>
            </div>
          </div>
          <pre className="max-h-64 overflow-auto rounded-lg bg-slate-950 p-3 text-xs text-slate-300">
            {task.diff_preview.join("\n") || "No textual diff lines."}
          </pre>
        </div>
      ))}
    </div>
  );
}
