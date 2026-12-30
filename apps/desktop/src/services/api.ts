import type {
  AuditRow,
  AutonomyLevel,
  DocumentSummary,
  Prerequisites,
  PrivacyMode,
  SearchHit,
  SnapshotRow,
  TaskState,
} from "../types/uda";

export class UdaApiClient {
  private baseUrl: string;
  private token: string;

  constructor(baseUrl: string, token: string) {
    this.baseUrl = baseUrl.replace(/\/$/, "");
    this.token = token;
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.baseUrl}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        "X-UDA-Token": this.token,
        ...(init?.headers ?? {}),
      },
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error ?? `HTTP ${res.status}`);
    }
    return data as T;
  }

  health(): Promise<{ status: string; workspace_id: string }> {
    return this.request("/health");
  }

  prerequisites(): Promise<Prerequisites> {
    return this.request("/api/v1/system/prerequisites");
  }

  listDocuments(): Promise<{ documents: DocumentSummary[] }> {
    return this.request("/api/v1/documents");
  }

  indexWorkspace(): Promise<{ indexed_files: number; skipped_unchanged: number }> {
    return this.request("/api/v1/documents/index", { method: "POST", body: "{}" });
  }

  searchDocuments(query: string): Promise<{ hits: SearchHit[] }> {
    return this.request("/api/v1/documents/search", {
      method: "POST",
      body: JSON.stringify({ query }),
    });
  }

  updateWorkspaceSettings(settings: {
    autonomy_level?: AutonomyLevel;
    privacy_mode?: PrivacyMode;
  }): Promise<{ autonomy_level: AutonomyLevel; privacy_mode: PrivacyMode }> {
    return this.request("/api/v1/workspaces/settings", {
      method: "POST",
      body: JSON.stringify(settings),
    });
  }

  createTask(payload: {
    instruction: string;
    target_relative_path: string;
    autonomy_level?: AutonomyLevel;
    plan?: Record<string, unknown>;
  }): Promise<TaskState> {
    return this.request("/api/v1/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  listTasks(): Promise<{ tasks: TaskState[] }> {
    return this.request("/api/v1/tasks");
  }

  approveTask(taskId: string): Promise<TaskState> {
    return this.request(`/api/v1/tasks/${taskId}/approve`, {
      method: "POST",
      body: "{}",
    });
  }

  cancelTask(taskId: string): Promise<TaskState> {
    return this.request(`/api/v1/tasks/${taskId}/cancel`, {
      method: "POST",
      body: "{}",
    });
  }

  listSnapshots(): Promise<{ snapshots: SnapshotRow[] }> {
    return this.request("/api/v1/snapshots");
  }

  rollbackSnapshot(snapshotId: string): Promise<{ snapshot_id: string; restored_sha256: string }> {
    return this.request("/api/v1/snapshots/rollback", {
      method: "POST",
      body: JSON.stringify({ snapshot_id: snapshotId }),
    });
  }

  listAudit(): Promise<{ audit_logs: AuditRow[] }> {
    return this.request("/api/v1/audit");
  }
}
