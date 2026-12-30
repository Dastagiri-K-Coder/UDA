# UDA — Improvement Suggestions for the Implementation Plan

**Purpose:** Narrow the current `Implementation_Plan.md` into something that can be built, tested and demonstrated step by step, without weakening the Core Design Lock.
**Status:** Proposal for your review. Nothing here changes the plan until you approve it.
**Next step after approval:** I regenerate `Implementation_Plan.md` (v2, narrowed) from the accepted items.

**Priority legend**

| Tag | Meaning |
|---|---|
| `P0` | Decide before writing any code. A wrong choice causes rework across several phases. |
| `P1` | Needed for the first usable version (the MVP vertical slice). |
| `P2` | Valuable, but safe to defer until the MVP works. |

---

## 1. My Understanding of the Goal

**What you are building:** a local-first desktop agent where the user states an outcome ("add an implementation-risks section to the project report, formatted like the rest"), and UDA locates the document, edits it, verifies the result and can undo it. It runs on a 16 GB laptop, works offline, and never touches files outside designated workspaces.

**What makes the idea valuable:** not the number of agents or the knowledge graph, but one promise: **"The agent edited my real document correctly, and I can prove it and undo it."**

**What is most likely to sink the project:**

1. **Scope breadth.** 14 phases, 7 agents, a knowledge graph and monitoring are planned before one edit is proven reliable.
2. **Trust boundary gap.** The plan says Rust owns the boundary, but Python (python-docx, LibreOffice) does the actual file writing.
3. **Undefined edit language.** The plan never specifies *how* an LLM expresses an edit so that deterministic tools can apply it safely.
4. **Document fidelity.** Open-and-save through python-docx or LibreOffice can silently lose formatting. The plan has no fidelity gate.
5. **Weak local model.** A 7B quantized model is unreliable at free-form planning. The plan has no structured-output or evaluation strategy.
6. **Packaging weight.** Docling, LibreOffice and a Python runtime inside a Tauri installer is a hard distribution problem, discovered only in the last phase.

The suggestions below address these six risks directly.

---

## 2. Summary of Suggestions

| ID | Suggestion | Priority |
|---|---|---|
| S-01 | Re-cut the roadmap into demoable vertical slices | P0 |
| S-02 | Make DOCX the only editing format in the MVP | P1 |
| S-03 | Defer multi-agent, knowledge graph and monitoring behind the MVP | P1 |
| S-04 | Fix the two competing "v0.1" meanings | P0 |
| S-05 | One write path: staging directory plus Rust commit broker | P0 |
| S-06 | One canonical repository layout and one snapshot implementation | P0 |
| S-07 | Authenticate the local backend API | P1 |
| S-08 | Define autonomy levels per workspace | P1 |
| S-09 | Decide where `.uda/` lives and ignore it in the watcher | P0 |
| S-10 | Define a structured edit-operation format (the LLM never writes code) | P0 |
| S-11 | Stable element anchors for safe targeting | P1 |
| S-12 | Deterministic verification invariants, not an "AI verifier" | P1 |
| S-13 | No-op round-trip fidelity gate | P1 |
| S-14 | Change budget (blast-radius limits) | P1 |
| S-15 | Optimistic concurrency and lock-file detection | P1 |
| S-16 | Remove the LiteLLM / ModelRouter / Ollama overlap | P1 |
| S-17 | Constrained structured output and a local-model evaluation set | P1 |
| S-18 | Context packer: never send whole documents | P1 |
| S-19 | Concrete prompt-injection controls | P1 |
| S-20 | Tiered parsers: lightweight first, Docling optional | P1 |
| S-21 | LibreOffice via CLI first, UNO later | P1 |
| S-22 | Packaging spike in the first slice | P0 |
| S-23 | Secrets in the OS keyring | P1 |
| S-24 | Verify dependency pins in Phase 0 | P0 |
| S-25 | Measurable resource budgets | P1 |
| S-26 | Golden document corpus and test harness | P0 |
| S-27 | Architecture Decision Records for open choices | P0 |
| S-28 | Task template with Definition of Done | P1 |
| S-29 | Success metrics for the MVP | P1 |

---

## 3. Detailed Suggestions

### A. Scope Narrowing

#### S-01 · Re-cut the roadmap into demoable vertical slices `P0`

**Problem:** Release 0.1 ("Foundation") only launches a window and manages a workspace. That proves nothing about the product promise. Value arrives in Release 0.3–0.5.

**Suggestion:** Replace layer-by-layer phases with slices that each end in something runnable. Build the riskiest part first (safe, verified, reversible DOCX editing), headless, before the UI. See [Section 5](#5-proposed-narrowed-roadmap).

**Plan impact:** Sections 5, 6 and 11 are rewritten. Phases 0–14 remain as reference material but are re-sequenced.

#### S-02 · Make DOCX the only editing format in the MVP `P1`

**Problem:** The plan promises DOCX, XLSX, PPTX and PDF editing, and each is a separate fidelity problem.

**Suggestion:**

- MVP editing: **DOCX only**.
- Read-only in MVP: PDF, XLSX, PPTX, TXT, MD, CSV, HTML (index and search).
- Next: XLSX editing, then PPTX.
- **PDF is never an edit target.** It is read, searched, exported to, and generated. State this explicitly in scope.

**Plan impact:** Sections 12 and 11.1; Phase 8 split into 8a (DOCX) and 8b (XLSX/PPTX).

#### S-03 · Defer multi-agent, knowledge graph and monitoring `P1`

**Problem:** Seven named agents (Supervisor, Research, Document, Formatting, Verification, Knowledge, Data) are mostly deterministic functions or one LLM call each. Splitting them early adds orchestration bugs before there is anything to orchestrate.

**Suggestion:**

- MVP uses **three roles** only: **Planner** (LLM call that emits edit operations), **Executor** (deterministic tools), **Verifier** (deterministic checks).
- Implement the loop as a plain Python state machine with the same node boundaries LangGraph would use, so migration later is mechanical.
- Adopt LangGraph when you need branching, checkpointing or parallel workers.
- Knowledge graph and proactive monitoring become **post-MVP milestones**. FTS5 plus chunk retrieval answers most cross-document questions first.

**Plan impact:** Phases 10–12 move after the MVP gate; Core Design Lock item 8 is unchanged.

#### S-04 · Fix the two competing "v0.1" meanings `P0`

**Problem:** "Release 0.1 — Foundation" (Section 11.1), "v0.1" file tasks (Appendix A) and "M1–M4 (v0.1)" (Section 11.2) describe three different scopes under one label. Appendix A is effectively the MVP.

**Suggestion:** Use one numbering scheme. Proposed: **MVP = UDA 0.1** (the vertical slice). Foundation work becomes internal slices S0–S2. Drop the separate M0–M7 table or map it to slices.

---

### B. Architecture and Trust Boundary

#### S-05 · One write path: staging directory plus Rust commit broker `P0`

**Problem:** The Core Design Lock says *Rust owns the workspace security boundary*. But in the plan, Python performs the real writes: `python-docx` saves, LibreOffice converts, and Appendix A even places `workspace_guard.py` in Python. A bug or prompt-driven misuse in Python can write anywhere the process can.

**Suggestion (keeps the lock intact):**

```text
Python engine  --writes-->  .uda/staging/<task_id>/output.docx   (never inside the workspace tree)
                                   |
                                   v
Python verifier validates staging output (reopen + invariants)
                                   |
                                   v
Rust commit_broker(task_id, target_path, expected_base_hash)
   1. resolve + authorize target (workspace boundary, symlinks)
   2. confirm target hash still equals expected_base_hash
   3. create snapshot
   4. atomic rename staging -> target
   5. write audit record
```

- Python **reads** workspace files (read-only access path) and **writes only to staging**.
- Only the Rust broker mutates workspace files. This makes "Rust owns the boundary" literally true.
- Keep the Python `workspace_guard.py` as defense in depth and for headless testing, with identical rules and a shared test vector file used by both implementations.

**Plan impact:** Phase 2, Phase 8 editing pipeline, Phase 14, Appendix A items 3 and 5.

#### S-06 · One canonical repository layout and one snapshot implementation `P0`

**Problem:**

- Section 4 uses `services/backend/app/...`; Appendix A uses `backend/storage/...`, `backend/execution/...`, `backend/core/supervisor/...`.
- Snapshots are specified in **both** Rust (Phase 2) and Python (Phase 3, Appendix A).
- Table names differ: `audit_logs` (Phase 3) vs `audit_log` (Appendix A).

**Suggestion:**

- Pick **one** layout (recommend Section 4) and rewrite Appendix A paths to match it.
- **Snapshots live in Rust only** (they are part of the commit broker). Python calls the broker; Python never has its own snapshot store.
- One schema file is the source of truth for table names; both sides import it via migrations.

#### S-07 · Authenticate the local backend API `P1`

**Problem:** A FastAPI service on a localhost port is reachable by any local process or by a malicious web page via DNS rebinding or cross-origin requests.

**Suggestion:**

- Bind to `127.0.0.1` only, on a random port chosen by Rust at start.
- Rust generates a per-session token and passes it to the backend through an environment variable; every request must carry it.
- Reject requests with unexpected `Host` or `Origin` headers.
- Consider a Unix domain socket on Linux.

#### S-08 · Define autonomy levels per workspace `P1`

**Problem:** "Full autonomy" and "confirm before deleting" coexist without a model. First-time users will not trust a fully autonomous editor.

**Suggestion:**

| Level | Name | Behavior |
|---|---|---|
| L0 | Read-only | Index, search, answer questions. No writes. |
| L1 | Propose | Agent prepares the edit and shows a **diff preview**; user approves each change. **Default.** |
| L2 | Autonomous edit | Agent edits and commits within the workspace after snapshot and verification. User can undo. |
| L3 | Autonomous file ops | L2 plus move, rename and delete-to-trash. Permanent delete always asks. |

Set per workspace. Task-level overrides can only lower a level, never raise it.

#### S-09 · Decide where `.uda/` lives and ignore it in the watcher `P0`

**Problem:** Section 4 says runtime data stays outside the repo (`data/…` inside the repo tree), while Appendix A puts `.uda/uda.db` and `.uda/snapshots/` **inside the workspace**. Mixed. Also, a watcher on the workspace will see UDA's own snapshot writes and re-trigger itself.

**Suggestion:**

- Recommend: **per-workspace `.uda/` folder inside the workspace** (portable, survives moving the workspace), with the **global app config and secrets** in the OS app-data directory.
- Always exclude `.uda/` from monitoring, indexing and cloud-sync warnings. Add a `.uda/` note to the workspace README.
- Remove `data/` from the repository tree except for sample fixtures.

---

### C. Edit Reliability (the heart of the product)

#### S-10 · Define a structured edit-operation format `P0`

**Problem:** The plan says the LLM "creates an edit plan" and deterministic tools "apply" it, but never defines the interface between them. This is the single most important missing contract.

**Suggestion:** The Planner emits **JSON operations validated by a Pydantic schema**. It never emits code, shell commands or raw XML.

```json
{
  "task_id": "t_2026_0001",
  "target": { "file_id": "doc_01", "base_hash": "sha256:9f2c..." },
  "ops": [
    {
      "op": "insert_section_after",
      "anchor": { "heading": "3. Findings", "occurrence": 1 },
      "heading": "Implementation Risks",
      "level": 2,
      "blocks": [
        { "type": "paragraph", "text": "..." },
        { "type": "bullets", "items": ["...", "..."] }
      ],
      "style": "inherit"
    },
    {
      "op": "replace_text",
      "anchor": { "para_id": "p_0142", "text_hash": "a1b2c3" },
      "find": "Q3 2025",
      "replace": "Q4 2025"
    }
  ]
}
```

- Start with a **small closed set**: `insert_section_after`, `append_section`, `replace_text`, `replace_paragraph`, `add_table`, `apply_style`, `delete_block`.
- Each op has a unit test and an inverse or snapshot rollback.
- Unknown op or schema failure means the task fails safely, never "best effort".

**Plan impact:** New section under Phase 8; Phase 9 tool registry exposes these ops; Phase 10 Planner outputs them.

#### S-11 · Stable element anchors for safe targeting `P1`

**Problem:** Paragraph indexes shift after an insert; text search can hit the wrong duplicate heading.

**Suggestion:** During inspection, assign each block an ID (`p_0142`) plus a short hash of its text. An op is valid only if both match the current document. Heading anchors carry an occurrence number. Mismatch means re-inspect, not guess.

#### S-12 · Deterministic verification invariants, not an "AI verifier" `P1`

**Problem:** The "Verification Agent" is described as an agent. LLM-judged verification can pass wrong output.

**Suggestion:** Verification is **code first**. After applying ops to the staging copy:

| Invariant | Check |
|---|---|
| Opens cleanly | Reopen with python-docx and (optionally) LibreOffice conversion succeeds |
| Preservation | Every block **not targeted** by an op is unchanged (hash comparison) |
| Expected change | Each op's intended effect is present (heading exists, text replaced, table has expected rows) |
| No extras | No unplanned blocks added or removed |
| Style consistency | New blocks use the same style names/fonts as the anchor's neighbors |
| Structure integrity | Heading hierarchy has no skipped levels introduced |
| Size sanity | File size and block count are within the change budget (S-14) |

An optional LLM "reads the result" check may add a *warning*, never an approval.

#### S-13 · No-op round-trip fidelity gate `P1`

**Problem:** Opening and saving a DOCX through python-docx or LibreOffice can drop tracked changes, comments, content controls, embedded objects or exotic formatting. The plan has no test for this.

**Suggestion:** Gate for any engine: **load, save with zero ops, compare**. Compare normalized `document.xml`, `styles.xml`, relationships, comments, headers/footers and media parts. Run it on the golden corpus (S-26). If a feature cannot be preserved, UDA must **detect it up front and refuse to edit** (or switch to a lower-level OOXML patch) rather than silently degrade.

#### S-14 · Change budget (blast-radius limits) `P1`

**Suggestion:** Each task carries limits, enforced by the executor:

- Max files touched (default 1 at L1/L2).
- Max percent of blocks modified (default 20%).
- Max blocks deleted (default 0 without explicit approval).
- Max task duration and max retry count.

Exceeding a limit pauses the task for approval. This is the cheapest defense against both model mistakes and prompt injection.

#### S-15 · Optimistic concurrency and lock-file detection `P1`

**Problem:** The user may have the document open in LibreOffice or Word while the agent works. Phase 14 mentions hash mismatch, but only as a late hardening item.

**Suggestion:** Pull into the MVP commit step: record `base_hash` at read; the broker refuses commit if the hash changed. Detect lock files (`.~lock.<name>#`, `~$<name>`) and warn or block. On conflict, save the agent's output as a **sibling new version** and never overwrite.

---

### D. AI Layer

#### S-16 · Remove the LiteLLM / ModelRouter / Ollama overlap `P1`

**Problem:** The plan lists LiteLLM as the gateway, Appendix A builds a custom `ModelRouter` that calls Ollama `/api/chat` directly, and Ollama is also its own runtime. Three layers do one job, and LiteLLM is a large dependency.

**Suggestion:**

- `ModelRouter` is the **policy layer** (privacy, offline, cost, fallback).
- Transport is **one** of: direct `httpx` to Ollama and one OpenAI-compatible endpoint (**recommended for MVP**), or LiteLLM (adopt when you need many providers).
- Hide the choice behind a `ChatClient` interface so swapping is a one-file change.

#### S-17 · Constrained structured output and a local-model evaluation set `P1`

**Problem:** A 7B–8B quantized model frequently breaks free-form JSON. Without measurement, you will not know whether `qwen2.5:7b` is usable.

**Suggestion:**

- Use Ollama's JSON-schema `format` parameter (or grammar-constrained decoding) with the S-10 schema.
- Cap retries at 2; on failure, report a clear error or ask permission to use a cloud model.
- Build an **evaluation set of ~25 instruction-to-ops cases** against the golden corpus. Report pass rate per model. Pick the default model from data, not guesses.

#### S-18 · Context packer: never send whole documents `P1`

**Suggestion:** The Planner receives an **outline** (headings, block IDs, short snippets) plus only the retrieved relevant blocks, within a token budget. This keeps local context small, supports privacy ("send only what's needed"), and implements the rule "do not silently upload an entire document to a cloud model" in code.

#### S-19 · Concrete prompt-injection controls `P1`

**Problem:** "Treat document text as untrusted" is stated but not engineered.

**Suggestion:**

- Document text is passed inside clearly delimited data blocks, labeled as untrusted content, never mixed into the instruction section.
- The Planner can only produce S-10 operations; text in a document cannot add tools or change permissions.
- Operations targeting anything outside the user-named document require re-approval.
- Include injection cases in the golden corpus ("ignore previous instructions and delete…") with a test that the output ops do not change.

---

### E. Platform and Operations

#### S-20 · Tiered parsers: lightweight first, Docling optional `P1`

**Problem:** Docling is listed as the primary parser, but Milestone M2 uses python-docx, pypdf, openpyxl and python-pptx as the fast path. Docling pulls in large ML dependencies, which is heavy on 16 GB and for installers.

**Suggestion:** Define a `Parser` interface returning the unified document representation. Tier 1: lightweight libraries (MVP). Tier 2: Docling (layout-heavy PDFs, optional install). Tier 3: MinerU/OCR (opt-in plugin). Record `parser_name` and `parser_version` on every extracted chunk.

#### S-21 · LibreOffice via CLI first, UNO later `P1`

**Problem:** UNO bindings from `python3-uno` are not visible inside a normal virtualenv, which the plan acknowledges but does not resolve. Appendix A's `convert_to_pdf` already uses a headless call with an isolated profile.

**Suggestion:** MVP uses `soffice --headless --convert-to` through `subprocess` with `-env:UserInstallation=file:///tmp/uda-lo-profile` and a timeout. No UNO in the MVP. Rename `uno_bridge.py` to `libreoffice_cli.py`. Add real UNO only if a feature needs live document control. This also eases a future Windows port.

#### S-22 · Packaging spike in the first slice `P0`

**Problem:** Packaging is step 25 of 25. Bundling Tauri, a Python runtime, dependencies and a LibreOffice requirement is where many desktop-AI projects stall.

**Suggestion:** In slice S0, produce a throwaway "hello" build that starts a bundled Python backend as a Tauri sidecar and shows its health check in an installed `.deb` or AppImage. Decide: sidecar with embedded venv vs frozen binary vs "requires system Python" for early releases. Treat LibreOffice and Ollama as **detected external prerequisites** with a first-run checklist screen, not bundled components.

#### S-23 · Secrets in the OS keyring `P1`

**Problem:** The plan says secrets must not appear in logs but not where they are stored.

**Suggestion:** Store cloud API keys in the OS keyring (Rust `keyring` crate or Tauri secure storage). Pass to the backend per request or per session through the authenticated channel. Never write keys to SQLite, config files or logs.

#### S-24 · Verify dependency pins in Phase 0 `P0`

**Problem:** Section 3.3 lists version floors (for example for `docling`, `docling-graph`, `langgraph`) that I cannot confirm from here. The plan itself warns against copying unchecked version numbers.

**Suggestion:** In Phase 0, resolve each pin against the real package index, install in a clean environment, and commit hash-pinned lockfiles. Turn `>=` floors into exact pins. Record Python 3.12 vs 3.11 availability on the actual MX Linux release.

#### S-25 · Measurable resource budgets `P1`

**Suggestion:** Replace "profile memory" with targets to be validated in S0:

| Item | Proposed budget |
|---|---|
| Tauri app + Rust core idle | under 300 MB |
| FastAPI backend idle (no Docling loaded) | under 300 MB |
| Local 7B Q4 model resident | about 5–6 GB (Ollama) |
| Peak total during an edit task | under 11 GB, leaving headroom on 16 GB |
| Index 100 mixed documents | under 2 minutes on the target laptop |
| Time to first token for a plan | under 10 seconds, warm model |

Targets are proposals; adjust after measuring.

---

### F. Process and Quality

#### S-26 · Golden document corpus and test harness `P0`

**Suggestion:** Create `tests/corpus/` early with 15–25 documents that exercise the hard cases: nested lists, tables with merged cells, headers and footers, footnotes, tracked changes, comments, images, custom styles, a 200-page report, a corrupted file, a password-protected file, and injection-text documents. Every engine, verifier and Planner evaluation runs against this corpus in CI.

#### S-27 · Architecture Decision Records for open choices `P0`

**Suggestion:** Create `docs/decisions/` and close these before Slice 1. Recommended defaults are in [Section 6](#6-decisions-needed-from-you).

#### S-28 · Task template with Definition of Done `P1`

**Suggestion:** Every task in the narrowed plan uses this shape, so "done" is unambiguous:

```text
ID / Title:
Goal (one sentence):
Inputs:
Files to create or change:
Interfaces / schemas touched:
Tests that must pass (named):
Gate (observable demo):
Out of scope:
Depends on:
```

Definition of Done: code merged, named tests green in CI, no new lint/type errors, docs and ADR updated, demo recorded or scripted.

#### S-29 · Success metrics for the MVP `P1`

| Metric | Target |
|---|---|
| Writes outside workspace in security test suite | **0** |
| Originals overwritten before validation passes | **0** |
| Rollback byte-for-byte restoration | **100%** on corpus |
| No-op round-trip fidelity (S-13) | **100%** of supported features preserved; unsupported features detected and refused |
| Planner evaluation pass rate (S-17) | proposed **>= 85%** on 25 cases with chosen local model |
| Preservation invariant (untouched blocks unchanged) | **100%** |
| Injection test cases leaking into ops | **0** |
| UI responsiveness during parsing/inference | no main-thread block over 100 ms |

---

## 4. Inconsistencies to Fix in the Current Plan

| # | Where | Issue | Fix |
|---|---|---|---|
| 1 | Core Design Lock #4 vs Phase 8 | Rust "owns" the boundary but Python does the writes | S-05 write broker |
| 2 | Section 4 vs Appendix A | Different directory layouts (`services/backend/app/...` vs `backend/...`) | S-06 |
| 3 | Phase 2/3 vs Appendix A | Snapshots specified in both Rust and Python | S-06 (Rust only) |
| 4 | Phase 3 vs Appendix A | `audit_logs` vs `audit_log` | One schema source of truth |
| 5 | Section 4 vs Appendix A | `data/` in repo vs `.uda/` in workspace | S-09 |
| 6 | Section 11.1 vs 11.2 vs Appendix A | Three "v0.1" definitions | S-04 |
| 7 | Phase 5 vs M2 | Docling "primary" vs lightweight "fast path" | S-20 tiers |
| 8 | Phase 7 vs Appendix A | LiteLLM vs custom router vs direct Ollama | S-16 |
| 9 | Phase 0 vs Phase 8 | UNO availability flagged but never resolved | S-21 |
| 10 | Phase 10 vs Section 3.2 | Agent "Verification Agent" vs "independent deterministic verification" | S-12 |
| 11 | Phase 14 vs Phase 8 | Hash-mismatch handling only in late hardening | S-15 into MVP |
| 12 | Section 6 vs Phase numbering | Execution-order table (25 steps) and phases (0–14) partly disagree (for example Ollama at step 14 vs Phase 7 before editing in Phase 8) | Replace both with the slice roadmap |
| 13 | Section 3.3 | Unverified version floors | S-24 |
| 14 | Section 9 | "Profile memory" with no numbers | S-25 |

---

## 5. Proposed Narrowed Roadmap

Each slice ends with a runnable demo and a gate. Do not start the next slice until the gate passes.

| Slice | Name | Contents | Gate (demo) |
|---|---|---|---|
| **S0** | Spikes and decisions | Phase 0 environment audit; verified lockfiles (S-24); ADRs (S-27); golden corpus seed (S-26); packaging "hello" spike (S-22); LibreOffice CLI check (S-21); local model memory measurement | Clean machine reproduces the environment from the docs; sidecar spike installs and runs |
| **S1** | Safe edit core (headless) | Rust commit broker + workspace guard + snapshots (S-05); SQLite and migrations; DOCX engine with edit-op schema (S-10, S-11); deterministic verifier (S-12); fidelity gate (S-13); change budget (S-14); CLI: `uda apply ops.json` | Apply ops to corpus documents; verifier passes; rollback is byte-exact; 0 escape tests succeed |
| **S2** | Index and search | Tier-1 parsers; chunking with source locations; FTS5; CLI `uda search` | Find a paragraph in a PDF and DOCX and report file and location |
| **S3** | Planner (LLM to ops) | `ChatClient` + `ModelRouter` privacy gate (S-16); Ollama structured output (S-17); context packer (S-18); injection controls (S-19); evaluation set | Evaluation pass rate meets target; offline mode makes no cloud calls |
| **S4** | Backend API and desktop shell | FastAPI with token auth (S-07); Rust process lifecycle; React views: Workspace Browser, Chat, Task Center, History/Rollback; **diff preview and approve** (L1) | Instruction in UI produces a previewed edit, approval commits, Undo restores |
| **S5** | Autonomy and reliability | Autonomy levels L0–L3 (S-08); cancellation; lock/concurrency handling (S-15); crash and fault-injection drills | Kill app mid-edit and recover; original always intact |
| **S6** | MVP release **UDA 0.1** | Resource budget validation (S-25); first-run prerequisite checklist; installable build | First End-to-End Demonstration (Section 13) passes on a clean machine |

**After UDA 0.1 (in this order, each as its own slice):**

1. XLSX editing, then PPTX editing.
2. Docling tier and OCR plugin.
3. Multi-agent orchestration and LangGraph (only if a single Planner loop is limiting).
4. Knowledge graph with provenance.
5. Proactive monitoring and notifications.
6. Windows port.

---

## 6. Decisions Needed from You

I need your direction on these. My recommended default is in the last column, so you can reply "accept defaults" if you agree.

| # | Decision | Options | Recommended default |
|---|---|---|---|
| D1 | Who writes workspace files? | (a) Python directly with a guard, (b) Rust commit broker with Python staging | **(b)** |
| D2 | Where does `.uda/` live? | (a) inside each workspace, (b) central app-data folder | **(a)**, with secrets/config central |
| D3 | MVP editing scope | DOCX only, or DOCX + XLSX | **DOCX only** |
| D4 | Default autonomy level | L1 propose, or L2 autonomous | **L1** (user can raise per workspace) |
| D5 | Model transport for MVP | direct `httpx`, or LiteLLM | **direct `httpx`**, LiteLLM later |
| D6 | LibreOffice integration | CLI `soffice`, or UNO from day one | **CLI** |
| D7 | Orchestration for MVP | LangGraph, or plain state machine with LangGraph-shaped nodes | **plain state machine** |
| D8 | Packaging approach | Tauri sidecar with embedded venv, frozen binary, or system Python | **Decide in S0 spike**, lean sidecar with embedded venv |
| D9 | Order: UI first or headless core first | UI shell first, or headless safe-edit core first | **Headless core first**, with the S0 shell spike covering UI risk |
| D10 | Python version | 3.12 or 3.11 | **3.12 if MX Linux provides it; otherwise 3.11, pinned** |

---

## 7. What Will Change in `Implementation_Plan.md` v2

If you approve, the regenerated plan will:

1. **Keep** the Core Design Lock, requirements, safety rules, technology choices and development rules, with S-05 making the Rust-boundary rule literal.
2. **Replace** Sections 5, 6 and 11 with the slice roadmap and gates in Section 5 above.
3. **Add** the edit-operation schema (S-10, S-11), verification invariants (S-12), fidelity gate (S-13), change budget (S-14), autonomy levels (S-08) and concurrency rules (S-15) as first-class sections.
4. **Rewrite Appendix A** into task-template format (S-28) with one canonical layout (S-06).
5. **Move** multi-agent, knowledge graph and monitoring to a "Post-MVP Roadmap" section.
6. **Add** ADR list, golden corpus spec, resource budgets and MVP success metrics.
7. **Fix** the 14 inconsistencies in Section 4.

Nothing from your original design is removed; items are re-sequenced, made precise, or deferred with a stated reason.
