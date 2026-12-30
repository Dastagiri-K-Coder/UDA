# ADR-003: Structured Edit Operations & Deterministic Verification

- **Status:** Accepted (Slice S0/S1)
- **Decision:** The AI Planner emits only validated JSON edit operations conforming to `packages/contracts/schemas/edit-ops.schema.json` (never Python code, shell commands, or raw XML). MVP editing targets DOCX only, using stable element anchors (`para_id` + `text_hash`, or `heading` + `occurrence`), a no-op round-trip fidelity gate, change budgets, and deterministic post-edit invariants.
