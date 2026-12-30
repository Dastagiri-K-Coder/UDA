import type { Prerequisites } from "../types/uda";

export function PrerequisiteBanner({ prereqs }: { prereqs: Prerequisites | null }) {
  if (!prereqs) return null;
  const items = [
    { label: "Rust Broker", ok: prereqs.rust_broker.ok },
    { label: "Python 3.12", ok: prereqs.python.ok },
    { label: "LibreOffice CLI", ok: prereqs.libreoffice.ok },
    { label: "Ollama (Local AI)", ok: prereqs.ollama.ok },
  ];
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-slate-800 bg-slate-900/70 px-6 py-2 text-xs">
      <span className="font-semibold text-slate-400">System Prerequisites:</span>
      {items.map((item) => (
        <span
          key={item.label}
          className={`rounded-full px-2.5 py-0.5 font-medium ${
            item.ok ? "bg-emerald-950 text-emerald-300" : "bg-amber-950 text-amber-300"
          }`}
        >
          {item.ok ? "OK" : "MISSING"} · {item.label}
        </span>
      ))}
    </div>
  );
}
