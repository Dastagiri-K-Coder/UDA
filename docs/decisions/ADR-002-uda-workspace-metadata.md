# ADR-002: Per-Workspace `.uda/` Metadata Directory

- **Status:** Accepted (Slice S0/S1)
- **Decision:** Store per-workspace runtime state inside `<workspace_root>/.uda/` (`uda.db`, `snapshots/`, `staging/`, `logs/`), and store global app configuration and secrets outside workspaces (OS app-data / OS keyring).
- **Consequences:** Workspaces remain portable, runtime data stays outside the UDA source repo, and filesystem watchers / indexers explicitly ignore `.uda/`.
