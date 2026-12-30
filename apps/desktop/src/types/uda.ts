export type AutonomyLevel =
  | "l0_read_only"
  | "l1_propose"
  | "l2_autonomous_edit"
  | "l3_autonomous_file_ops";

export type PrivacyMode = "local_first" | "hybrid" | "offline_only";

export interface DocumentSummary {
  id: string;
  relative_path: string;
  file_name: string;
  extension: string;
  sha256: string;
  size_bytes: number;
  indexed_at_ms: number;
}

export interface SearchHit {
  document_id: string;
  chunk_id: string;
  relative_path: string;
  section: string | null;
  page_number: number | null;
  para_id: string | null;
  snippet: string;
  rank: number;
}

export interface VerificationReport {
  passed: boolean;
  checks: string[];
  failures: string[];
  libreoffice_pdf_bytes: number | null;
}

export interface TaskState {
  task_id: string;
  workspace_id: string;
  instruction: string;
  target_relative_path: string;
  autonomy_level: AutonomyLevel;
  status: string;
  plan: {
    task_id: string;
    target: { relative_path: string; base_hash: string };
    ops: Array<Record<string, unknown>>;
  } | null;
  diff_preview: string[];
  verification: VerificationReport | null;
  snapshot_id: string | NoneOrString;
  audit_id: string | null;
  conflict_relative_path: string | null;
  error: string | null;
}

type NoneOrString = string | null;

export interface SnapshotRow {
  id: string;
  workspace_id: string;
  target_relative_path: string;
  sha256: string;
  snapshot_file_name: string;
  size_bytes: number;
  task_id: string | null;
  created_at_ms: number;
}

export interface AuditRow {
  id: string;
  action: string;
  target_path: string | null;
  status: string;
  details_json: string | null;
  created_at_ms: number;
}

export interface Prerequisites {
  python: { ok: boolean; version: string };
  libreoffice: { ok: boolean; path: string | null };
  ollama: { ok: boolean; path: string | null };
  rust_broker: { ok: boolean; path: string };
}
