# ADR-001: Rust Commit Broker & Single Workspace Write Path

- **Status:** Accepted (Slice S0/S1)
- **Context:** Core Design Lock #4 states that Rust owns the workspace security boundary, while Python runs document engines (`python-docx`, `pypdf`) and verification. If Python writes directly into the workspace, a bug or misuse in Python bypasses the Rust boundary.
- **Decision:**
  1. Python reads workspace documents read-only and writes generated/edited outputs only to `.uda/staging/<task_id>/`.
  2. Python runs deterministic verification against the staging output.
  3. Only the Rust `commit_broker` mutates files inside an authorized workspace:
     - Canonicalizes and authorizes target path against registered workspace root (rejecting traversal and external symlinks).
     - Verifies `expected_base_hash` matches current target SHA-256 (optimistic concurrency) and checks for office lock files.
     - Creates a byte-exact snapshot in `.uda/snapshots/`.
     - Atomically replaces target from staging (same-filesystem rename or staged atomic swap).
     - Appends a structured audit record.
  4. Python maintains an identical `workspace_guard` implementation for defense-in-depth and headless testing, verified against shared test vectors in `packages/contracts/schemas/workspace-guard-vectors.json`.
