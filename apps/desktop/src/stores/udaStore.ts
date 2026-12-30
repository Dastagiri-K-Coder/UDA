import { create } from "zustand";
import { UdaApiClient } from "../services/api";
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

export type ActiveTab = "workspace" | "chat" | "tasks" | "history";

interface UdaState {
  client: UdaApiClient;
  activeTab: ActiveTab;
  connected: boolean;
  error: string | null;
  autonomyLevel: AutonomyLevel;
  privacyMode: PrivacyMode;
  prerequisites: Prerequisites | null;
  documents: DocumentSummary[];
  searchHits: SearchHit[];
  tasks: TaskState[];
  snapshots: SnapshotRow[];
  auditLogs: AuditRow[];
  selectedTarget: string;

  setTab: (tab: ActiveTab) => void;
  setSelectedTarget: (relPath: string) => void;
  refreshAll: () => Promise<void>;
  reindex: () => Promise<void>;
  search: (query: string) => Promise<void>;
  setAutonomyLevel: (level: AutonomyLevel) => Promise<void>;
  setPrivacyMode: (mode: PrivacyMode) => Promise<void>;
  submitTask: (instruction: string, targetRelativePath: string) => Promise<void>;
  approveTask: (taskId: string) => Promise<void>;
  cancelTask: (taskId: string) => Promise<void>;
  rollback: (snapshotId: string) => Promise<void>;
}

const initialUrl = import.meta.env.VITE_UDA_API_URL ?? "http://127.0.0.1:8765";
const initialToken = import.meta.env.VITE_UDA_SESSION_TOKEN ?? "";

export const useUdaStore = create<UdaState>((set, get) => ({
  client: new UdaApiClient(initialUrl, initialToken),
  activeTab: "workspace",
  connected: false,
  error: null,
  autonomyLevel: "l1_propose",
  privacyMode: "local_first",
  prerequisites: null,
  documents: [],
  searchHits: [],
  tasks: [],
  snapshots: [],
  auditLogs: [],
  selectedTarget: "",

  setTab: (activeTab) => set({ activeTab }),
  setSelectedTarget: (selectedTarget) => set({ selectedTarget }),

  refreshAll: async () => {
    const { client } = get();
    try {
      await client.health();
      const [prereqs, docs, tasks, snaps, audit] = await Promise.all([
        client.prerequisites(),
        client.listDocuments(),
        client.listTasks(),
        client.listSnapshots(),
        client.listAudit(),
      ]);
      set({
        connected: true,
        error: null,
        prerequisites: prereqs,
        documents: docs.documents,
        tasks: tasks.tasks,
        snapshots: snaps.snapshots,
        auditLogs: audit.audit_logs,
      });
    } catch (e) {
      set({ connected: false, error: (e as Error).message });
    }
  },

  reindex: async () => {
    await get().client.indexWorkspace();
    await get().refreshAll();
  },

  search: async (query) => {
    if (!query.trim()) {
      set({ searchHits: [] });
      return;
    }
    const res = await get().client.searchDocuments(query);
    set({ searchHits: res.hits });
  },

  setAutonomyLevel: async (level) => {
    const updated = await get().client.updateWorkspaceSettings({ autonomy_level: level });
    set({ autonomyLevel: updated.autonomy_level });
  },

  setPrivacyMode: async (mode) => {
    const updated = await get().client.updateWorkspaceSettings({ privacy_mode: mode });
    set({ privacyMode: updated.privacy_mode });
  },

  submitTask: async (instruction, targetRelativePath) => {
    await get().client.createTask({ instruction, target_relative_path: targetRelativePath });
    await get().refreshAll();
    set({ activeTab: "chat" });
  },

  approveTask: async (taskId) => {
    await get().client.approveTask(taskId);
    await get().refreshAll();
  },

  cancelTask: async (taskId) => {
    await get().client.cancelTask(taskId);
    await get().refreshAll();
  },

  rollback: async (snapshotId) => {
    await get().client.rollbackSnapshot(snapshotId);
    await get().refreshAll();
  },
}));
