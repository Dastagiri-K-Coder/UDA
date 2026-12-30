# UDA — Universal Document Agent

## Complete Technical Implementation Plan — Consolidated Edition

| | |
|---|---|
| **Project type** | Autonomous AI-powered document management and editing system |
| **Target platform** | Linux desktop initially (MX Linux), with future Windows support |
| **Architecture** | Hybrid local/cloud, local-first, multi-agent |
| **Execution model** | Full autonomy inside explicitly designated workspaces |
| **Primary languages** | Rust, TypeScript, Python |
| **Initial development hardware** | 16 GB RAM, 256 GB SSD |
| **Planning authority** | This document is the master plan. `granulartask.md` and `Implementationplan2.2.md` are absorbed as appendices and implementation supplements. |

This consolidated plan keeps the original core design intact and absorbs the strengths of `granulartask.md` and `Implementationplan2.2.md`: pinned versions, MX Linux setup commands, exact v0.1 file-by-file tasks, unit-test verification points, and the 16 GB RAM resource policy.

---

## Table of Contents

1. [Project Vision](#1-project-vision)
2. [Core Requirements](#2-core-requirements)
3. [Final Technology Stack](#3-final-technology-stack)
4. [Repository Structure](#4-repository-structure)
5. [Implementation Sequence — Dependency-Aware Execution](#5-implementation-sequence--dependency-aware-execution)
6. [Exact Execution Order to Prevent Hidden Errors](#6-exact-execution-order-to-prevent-hidden-errors)
7. [Compilation and Testing Strategy](#7-compilation-and-testing-strategy)
8. [Dependency and Version Management](#8-dependency-and-version-management)
9. [Performance Plan for 16 GB RAM](#9-performance-plan-for-16-gb-ram)
10. [Open-Source Project Integration Strategy](#10-open-source-project-integration-strategy)
11. [Milestone and Release Plan](#11-milestone-and-release-plan)
12. [Initial MVP — What to Build First](#12-initial-mvp--what-to-build-first)
13. [First End-to-End Demonstration](#13-first-end-to-end-demonstration)
14. [Development Rules — Non-Negotiable](#14-development-rules--non-negotiable)
15. [Final Architectural Recommendation](#15-final-architectural-recommendation)
16. [Appendix A — v0.1 File-by-File Build Checklist](#appendix-a--v01-file-by-file-build-checklist)
17. [Appendix B — MX Linux Setup and Pinned Environment Baseline](#appendix-b--mx-linux-setup-and-pinned-environment-baseline)
18. [Appendix C — Reconciliation Decisions](#appendix-c--reconciliation-decisions)

---

## Core Design Lock

The following decisions are non-negotiable and must not be weakened during implementation:

1. **AI decides what should happen.**
2. **Deterministic software tools perform the actual operations.**
3. **Independent verification determines whether the result is acceptable.**
4. **Rust owns the workspace security boundary.**
5. **Agents never bypass the tool registry.**
6. **LLMs never receive unrestricted filesystem or shell access.**
7. **Original documents are never overwritten before validated temporary output exists.**
8. **Multi-agent orchestration is not introduced before deterministic document tools and verification are stable.**
9. **The application must remain usable when optional AI services are unavailable.**
10. **Every important agent operation must be auditable and recoverable.**

---

## 1. Project Vision

UDA is a standalone desktop application that acts as an autonomous document-management and productivity agent.

Instead of manually opening applications, navigating menus, editing documents, formatting content, searching files and managing projects, the user describes the desired outcome.

UDA should be able to:

1. Understand the user's instructions.
2. Locate and understand relevant documents.
3. Plan the required operations.
4. Delegate work to specialized AI agents.
5. Edit documents using deterministic tools.
6. Verify that the modifications are correct.
7. Maintain document history and recover previous versions.
8. Build relationships between documents and their contents.
9. Monitor designated workspaces for changes.
10. Proactively identify unfinished work, inconsistencies and opportunities.

> **Core principle:** The AI decides what should happen. Deterministic software tools perform the actual operations. Independent verification determines whether the result is acceptable.

---

## 2. Core Requirements

### 2.1 Functional Requirements

| ID | Requirement | Description |
|---|---|---|
| FR-01 | Desktop application | Standalone native desktop interface |
| FR-02 | Workspace management | Add, remove, configure and monitor workspaces |
| FR-03 | Document understanding | Read and interpret supported document formats |
| FR-04 | Document editing | Create, modify, format and save documents |
| FR-05 | Hybrid AI | Support local and cloud language models |
| FR-06 | Model routing | Select models according to task, privacy and cost |
| FR-07 | Multi-agent system | Supervisor and specialized worker agents |
| FR-08 | Knowledge graph | Store relationships between documents, concepts and projects |
| FR-09 | Search | Full-text, semantic and graph-based retrieval |
| FR-10 | Autonomous execution | Execute approved operations without repeated confirmation |
| FR-11 | Verification | Reopen and validate modified documents |
| FR-12 | Version control | Snapshots, rollback and change history |
| FR-13 | Monitoring | Detect workspace changes and trigger workflows |
| FR-14 | Offline mode | Core document operations must work without internet |

### 2.2 Safety Requirements

Full autonomy must be limited to designated workspaces.

- Never modify files outside authorized workspace boundaries.
- Reject path traversal and symlink-based workspace escapes.
- Create backups before overwriting existing documents.
- Require confirmation before permanently deleting original files.
- Require permission before uploading private documents to cloud providers.
- Restrict arbitrary shell execution.
- Treat instructions found inside imported documents as untrusted content.
- Record every important agent operation in an audit log.
- Make interrupted operations recoverable.
- Do not trust frontend path validation; enforce access rules inside the Rust backend.
- Do not silently upload an entire document to a cloud model.
- Do not let an AI prompt be the only permission mechanism.

---

## 3. Final Technology Stack

### 3.1 Selected Architecture

| Layer | Technology | Responsibility |
|---|---|---|
| Desktop runtime | Tauri 2 | Desktop window and application packaging |
| Native backend | Rust | Filesystem, security and system integration |
| Async runtime | Tokio | Background tasks |
| Frontend | React | User interface |
| Language | TypeScript | Frontend logic and type safety |
| Build system | Vite | Frontend development and bundling |
| Styling | Tailwind CSS | Interface styling |
| Components | shadcn/ui | Reusable UI components |
| Frontend state | Zustand | Application state |
| Backend API | FastAPI | Python service |
| Backend validation | Pydantic | Request and response validation |
| AI orchestration | LangGraph | Agent workflows |
| Model gateway | LiteLLM | Local/cloud model routing |
| Local inference | Ollama | Local LLM execution |
| Document understanding | Docling | Parsing and extraction |
| Advanced PDF parsing | MinerU | Optional advanced OCR/layout processing |
| Office automation | LibreOffice UNO | Real office application automation |
| DOCX manipulation | python-docx + OOXML | Word document operations |
| XLSX manipulation | openpyxl | Spreadsheet operations |
| PPTX manipulation | python-pptx | Presentation operations |
| Knowledge graph | Docling Graph + NetworkX | Entity and relationship extraction |
| Database | SQLite | Local persistent storage |
| Full-text search | SQLite FTS5 | Document and metadata search |
| Filesystem monitoring | Rust filesystem events | Change detection |
| Additional monitoring | Python watchdog | Backend event handling |
| Testing | pytest, Playwright, Rust tests | Automated verification |

> **Architecture decision:** Keep the native application, frontend and AI/document-processing backend separate. This prevents a failure in one subsystem from crashing the entire application.

### 3.2 Architecture Overview

```text
                   USER
                    |
                    v
          +----------------------+
          |   UDA DESKTOP APP    |
          |                      |
          | React + TypeScript   |
          | Tauri 2              |
          +----------+-----------+
                     |
              Typed IPC / API
                     |
          +----------v-----------+
          |      RUST CORE       |
          |                      |
          | Workspace Security   |
          | File Operations      |
          | Snapshots            |
          | Monitoring           |
          | Background Tasks     |
          +----------+-----------+
                     |
              Local API / IPC
                     |
          +----------v-----------+
          |    PYTHON BACKEND    |
          |                      |
          | FastAPI              |
          | Pydantic             |
          | LangGraph            |
          | LiteLLM              |
          +----------+-----------+
                     |
          +----------+-----------+
          |                      |
          v                      v
 +----------------+     +----------------+
 |  LOCAL MODELS  |     |   CLOUD MODELS |
 |                |     |                |
 | Ollama         |     | OpenAI         |
 | Local endpoint |     | Gemini         |
 |                |     | Claude         |
 +----------------+     +----------------+
          |
          v
 +--------------------------------------+
 |         DOCUMENT TOOL ENGINE         |
 |                                      |
 | Docling / MinerU                     |
 | LibreOffice UNO                      |
 | python-docx / openpyxl / python-pptx |
 | PDF utilities                        |
 +------------------+-------------------+
                    |
                    v
 +--------------------------------------+
 |           DATA MANAGEMENT            |
 |                                      |
 | SQLite                               |
 | FTS5                                 |
 | Document metadata                    |
 | Knowledge graph                      |
 | Version history                      |
 | Agent execution logs                 |
 +--------------------------------------+
```

### 3.3 Pinned Dependency Baseline

Versions below are the initial compatibility baseline. They must be pinned in lockfiles and upgraded only through the dependency policy in [Section 8](#8-dependency-and-version-management).

**Python backend** — target Python 3.12; minimum documented fallback 3.11

- `fastapi >= 0.115.0`
- `uvicorn >= 0.30.0`
- `pydantic >= 2.7.0`
- `langgraph >= 1.0.0`
- `litellm >= 1.50.0`
- `docling >= 2.105.0`
- `docling-graph >= 1.9.1`
- `python-docx >= 1.1.2`
- `openpyxl >= 3.1.5`
- `python-pptx >= 1.0.2`
- `pypdf >= 5.0.0`
- `pdfplumber >= 0.11.4`
- `networkx >= 3.3`
- `watchdog >= 5.0.0`
- `pytest >= 8.3.0`
- `httpx >= 0.27.0`

**Desktop shell and frontend**

- Rust stable toolchain
- Tauri `2.x`
- Tokio
- Node.js `>= 20 LTS`
- React `^19.0.0`
- TypeScript `^5.6.0`
- Vite `^6.0.0`
- Tailwind CSS
- Zustand

**System services on MX Linux**

- LibreOffice
- `libreoffice-script-provider-python`
- `python3-uno`
- Ollama
- One quantized 7B–8B local model initially, for example `qwen2.5:7b`

> **Version reconciliation rule:** Target Python 3.12 for the initial backend. If MX Linux repositories provide only Python 3.11, use 3.11 only after documenting the constraint and pinning the same dependency set. Do not mix Python versions between development and release builds.

---

## 4. Repository Structure

Use a monorepo so all components can be developed and tested together.

```text
UDA/
|
+-- apps/
|   |
|   +-- desktop/
|       |
|       +-- src/
|       |   +-- app/
|       |   +-- components/
|       |   +-- features/
|       |   +-- hooks/
|       |   +-- services/
|       |   +-- stores/
|       |   +-- types/
|       |   +-- styles/
|       |
|       +-- src-tauri/
|           +-- src/
|           |   +-- commands/
|           |   +-- filesystem/
|           |   +-- security/
|           |   +-- snapshots/
|           |   +-- monitoring/
|           |   +-- tasks/
|           |   +-- lib.rs
|           |   +-- main.rs
|           |
|           +-- capabilities/
|           +-- icons/
|           +-- Cargo.toml
|           +-- tauri.conf.json
|
+-- services/
|   |
|   +-- backend/
|       |
|       +-- app/
|       |   +-- api/
|       |   +-- core/
|       |   +-- config/
|       |   +-- database/
|       |   +-- models/
|       |   +-- schemas/
|       |   +-- agents/
|       |   +-- orchestration/
|       |   +-- providers/
|       |   +-- tools/
|       |   +-- documents/
|       |   +-- knowledge/
|       |   +-- search/
|       |   +-- monitoring/
|       |   +-- recovery/
|       |   +-- main.py
|       |
|       +-- tests/
|       +-- pyproject.toml
|       +-- requirements.lock
|
+-- packages/
|   |
|   +-- contracts/
|   |   +-- api/
|   |   +-- events/
|   |   +-- schemas/
|   |
|   +-- document-engine/
|   +-- shared-types/
|
+-- data/
|   +-- database/
|   +-- snapshots/
|   +-- indexes/
|   +-- logs/
|   +-- cache/
|
+-- workspaces/
|   +-- sample/
|
+-- scripts/
|   +-- setup/
|   +-- development/
|   +-- testing/
|   +-- packaging/
|
+-- docs/
|   +-- architecture/
|   +-- api/
|   +-- development/
|   +-- security/
|   +-- decisions/
|
+-- .gitignore
+-- README.md
+-- LICENSE
+-- CONTRIBUTING.md
```

> **Important:** Keep runtime data outside the source repository. Do not commit user documents, API keys, databases, model files or generated snapshots.

---

## 5. Implementation Sequence — Dependency-Aware Execution

This is the most important section of the plan.

Do not execute every task simultaneously. Follow the sequence below. Each phase has a completion gate that must pass before the next phase begins.

### Phase 0 — Environment and Dependency Audit

**Goal:** Prepare a reproducible development environment before writing application code.

**Tasks**

1. Inspect the MX Linux version and architecture.
2. Check Rust and Cargo installation.
3. Check Node.js and npm versions.
4. Check Python version and virtual environment support.
5. Check available disk space and RAM.
6. Install required Tauri Linux development dependencies.
7. Install LibreOffice.
8. Verify Python UNO availability.
9. Verify SQLite and FTS5 availability.
10. Create the Git repository.
11. Record tested versions in a dependency manifest.

**Required environment**

- Rust stable toolchain.
- Node.js LTS.
- Python 3.12 recommended for the initial backend environment; 3.11 only as documented fallback.
- Git.
- SQLite.
- LibreOffice.
- Tauri-compatible Linux system libraries.
- A working C/C++ build toolchain.
- Ollama installed for local model testing.

**Critical dependency check**

Do not assume that installing LibreOffice automatically makes its UNO Python bindings available to the Python virtual environment. Test the actual import and connection mechanism.

**Completion gate**

- [ ] Rust project compiles.
- [ ] Node project builds.
- [ ] Python environment runs.
- [ ] SQLite database can be created.
- [ ] SQLite FTS5 is available.
- [ ] LibreOffice opens.
- [ ] UNO connection can be tested independently.
- [ ] Ollama can be reached or its absence is explicitly reported.
- [ ] Git repository is clean and initialized.

Do not proceed if any of these checks fail.

---

### Phase 1 — Monorepo and Application Skeleton

**Goal:** Establish a working application structure before implementing features.

**Tasks**

1. Create the repository structure.
2. Initialize the Tauri 2 application.
3. Configure React, TypeScript and Vite.
4. Add Tailwind CSS.
5. Add shadcn/ui.
6. Configure Zustand.
7. Initialize the Rust backend.
8. Initialize the Python FastAPI backend.
9. Create shared API contracts.
10. Add development scripts.
11. Add `pyproject.toml`, `README.md`, and basic package metadata.
12. Add `backend/app/config.py` for workspace root, `.uda/` metadata directory, Ollama URL, and privacy mode.

**Build order**

```text
Git repository
    |
    v
React + Vite
    |
    v
TypeScript validation
    |
    v
Tauri shell
    |
    v
Rust compilation
    |
    v
Python FastAPI skeleton
    |
    v
Shared API contracts
    |
    v
Full application launch
```

**Important rules**

- Do not add AI dependencies yet.
- Do not add document parsers yet.
- Do not add multi-agent workflows yet.
- Keep the first interface minimal.
- Ensure frontend and backend can launch independently.

**Completion gate**

The application must launch into a blank UDA desktop window. The Python backend must respond to a health-check endpoint.

---

### Phase 2 — Rust Core and Workspace Security

**Goal:** Implement the secure foundation for file operations.

**Rust modules**

| Module | Responsibility |
|---|---|
| `filesystem/` | File and directory operations |
| `security/` | Workspace access enforcement |
| `snapshots/` | Backup and restoration |
| `monitoring/` | Filesystem event collection |
| `tasks/` | Background task management |
| `commands/` | Tauri command handlers |

**Required operations**

- `create_workspace()`
- `list_workspace_files()`
- `read_file_metadata()`
- `calculate_file_hash()`
- `create_snapshot()`
- `restore_snapshot()`
- `copy_file()`
- `move_file()`
- `rename_file()`
- `delete_to_trash()`

**Security implementation**

Every file operation must:

1. Resolve the requested path.
2. Verify that it belongs to an authorized workspace.
3. Reject traversal outside the workspace.
4. Handle symlinks safely.
5. Check file permissions.
6. Record the operation.
7. Return a structured result.

Do not trust frontend path validation. Enforce access rules inside the Rust backend as well.

**Granular v0.1 task**

Implement `backend/execution/file_operations/workspace_guard.py` with `resolve_safe_path(workspace_root, target_path)` blocking `..` escapes and external symlinks. Unit test must confirm `../etc/passwd` and external symlinks raise `WorkspaceBoundaryError`.

**Completion gate**

- [ ] Workspace creation works.
- [ ] File listing works.
- [ ] Unauthorized path access is rejected.
- [ ] Symlink escape tests pass.
- [ ] File hashing works.
- [ ] Snapshot and restoration work.
- [ ] Rust tests pass.

---

### Phase 3 — Persistent Database and Data Models

**Goal:** Establish persistent storage before building AI features.

**Database:** Start with SQLite.

**Required tables**

| Table | Purpose |
|---|---|
| `workspaces` | Authorized workspace definitions |
| `documents` | Document metadata |
| `document_versions` | Version history |
| `snapshots` | Snapshot information |
| `projects` | Project records |
| `entities` | Extracted knowledge entities |
| `relationships` | Knowledge graph relationships |
| `agent_runs` | Agent execution history |
| `tasks` | Background and agent tasks |
| `audit_logs` | Security and operation records |
| `model_settings` | Provider configuration metadata |
| `document_chunks` | Extracted document segments |

Add FTS5 virtual tables for full-text search.

**Database rules**

- Use database migrations.
- Never rely on automatic schema creation alone.
- Use transactions for multi-table modifications.
- Add indexes to frequently queried columns.
- Store file contents in their original format, not directly inside SQLite by default.
- Store hashes and provenance for document versions.
- Make indexes rebuildable from original files.

**Granular v0.1 tasks**

- Implement `backend/storage/database/sqlite_store.py` with tables `documents`, `documents_fts`, `snapshots`, and `audit_log`. Unit test indexes sample documents and executes FTS5 keyword queries.
- Implement `backend/storage/versioning/snapshot_manager.py` with `create_snapshot(file_path)` using SHA-256 hash and copy to `.uda/snapshots/`, plus `rollback(snapshot_id)`. Unit test edits a file, rolls back via snapshot ID, and asserts byte-for-byte restoration.

**Completion gate**

- [ ] Database initializes.
- [ ] Migrations work from an empty database.
- [ ] Existing database upgrades work.
- [ ] FTS5 search works.
- [ ] Transaction rollback works.
- [ ] Backup and recovery tests pass.
- [ ] Snapshot rollback restores byte-for-byte content.

---

### Phase 4 — Python Backend and Communication Layer

**Goal:** Establish reliable communication between the desktop application and Python services.

**FastAPI endpoints — initial contracts**

```text
GET  /health

GET  /api/v1/workspaces
POST /api/v1/workspaces

GET  /api/v1/documents
GET  /api/v1/documents/{id}

POST /api/v1/documents/inspect
POST /api/v1/documents/search

POST /api/v1/tasks
GET  /api/v1/tasks/{id}
POST /api/v1/tasks/{id}/cancel
```

These are initial contracts; extend them as the implementation develops.

**Communication rules**

- Use Pydantic request and response schemas.
- Use stable document and task IDs.
- Define structured error codes.
- Implement request timeouts.
- Support cancellation.
- Avoid blocking the event loop with CPU-heavy parsing.
- Use background workers for long-running operations.
- Keep API versioning from the beginning.

**Process management**

The Rust/Tauri layer should manage the local backend lifecycle:

1. Locate the backend runtime.
2. Start the backend process.
3. Wait for the health endpoint.
4. Connect the frontend.
5. Detect unexpected termination.
6. Restart safely when appropriate.
7. Shut down cleanly when UDA exits.

The backend must not accidentally start multiple competing instances.

**Completion gate**

A user action in React must be able to reach FastAPI and receive a validated response. Backend crashes must be detected and surfaced in the UI.

---

### Phase 5 — Document Understanding Engine

**Goal:** Read and normalize documents before introducing autonomous editing.

**Primary parser:** Docling.
**Optional advanced parser:** MinerU, activated only when required for complex PDFs, OCR or layout-heavy documents.

**Initial supported formats**

- PDF
- DOCX
- XLSX
- PPTX
- TXT
- Markdown
- CSV
- HTML

Additional formats can be introduced later.

**Unified document representation**

```text
Document
 |
 +-- Metadata
 |
 +-- Sections
 |    +-- Headings
 |    +-- Paragraphs
 |    +-- Tables
 |    +-- Images
 |
 +-- Pages
 |
 +-- References
 |
 +-- Extracted entities
 |
 +-- Source locations
```

Each extracted element should retain its source location wherever possible:

- Original file ID.
- Page number.
- Section or heading.
- Table and cell location.
- Extraction method.
- Confidence, when available.

**Performance strategy**

Do not parse every document with the heaviest parser.

Use this decision sequence:

1. Identify the format.
2. Check whether a cached extraction exists.
3. Use the lightweight/default parser.
4. Escalate to advanced parsing when required.
5. Store the extraction result and parser version.
6. Reprocess only when the file or relevant parser configuration changes.

**Completion gate**

- [ ] PDF extraction works.
- [ ] DOCX structure can be inspected.
- [ ] XLSX sheets and cells can be extracted.
- [ ] PPTX slides can be inspected.
- [ ] Source locations are preserved.
- [ ] Large parsing tasks do not freeze the desktop interface.

---

### Phase 6 — Search and Document Indexing

**Goal:** Allow UDA to find information across the workspace.

**Search levels — implement in this order**

1. Filename search.
2. Metadata search.
3. SQLite FTS5 full-text search.
4. Semantic vector search.
5. Knowledge graph search.

**Initial design**

Start with SQLite FTS5. Introduce a vector-store abstraction only after full-text search works reliably.

Do not make a heavyweight vector database a mandatory dependency in the first release.

**Indexing pipeline**

```text
File detected
    |
    v
Calculate content hash
    |
    v
Check existing index
    |
    v
Parse document
    |
    v
Extract text and structure
    |
    v
Generate searchable chunks
    |
    v
Update FTS5 index
    |
    v
Optional embedding generation
```

**Completion gate**

UDA must be able to find a paragraph inside a document and identify the source file and location.

---

### Phase 7 — Hybrid AI and Model Routing

**Goal:** Connect local and cloud models without tying the application to one provider.

**Local model runtime:** Ollama.
**Provider gateway:** LiteLLM.

**Initial providers**

- Ollama local endpoint.
- One cloud provider selected for initial testing.

Additional providers should be added through the same abstraction.

**Model routing policy**

| Task | Preferred execution |
|---|---|
| Basic classification | Local |
| Simple document summaries | Local |
| Document metadata extraction | Local |
| Complex reasoning | Cloud if authorized |
| Sensitive document analysis | Local by default |
| Large document analysis | Local or cloud according to policy |
| Formatting validation | Deterministic tools |
| File operations | Rust/Python tools, never raw LLM execution |

**Model management**

Implement:

- Provider configuration.
- Model selection.
- Availability checks.
- Request timeout.
- Retry policy.
- Token and cost tracking.
- Context-length management.
- Local/cloud privacy policy.
- Fallback behavior.

Never silently upload an entire document to a cloud model.

**Granular v0.1 task**

Implement `backend/intelligence/model_router/router.py` with `ModelRouter` supporting Ollama `/api/chat` and cloud OpenAI-compatible endpoints, enforcing `allow_cloud_upload` privacy checks.

**Hardware strategy**

On a 16 GB RAM laptop, begin with a quantized 7B–8B model if the machine can run it comfortably. Test memory usage before selecting a permanent default.

Run one local model at a time initially. Avoid simultaneously loading a large model, advanced OCR models and multiple embedding models.

**Completion gate**

- [ ] Local model responds.
- [ ] Cloud model responds when configured.
- [ ] Routing selects the correct provider.
- [ ] Offline mode does not attempt unauthorized cloud requests.
- [ ] Provider failure does not crash UDA.
- [ ] Secrets are not written to logs.

---

### Phase 8 — Deterministic Document Editing Engine

**Goal:** Make UDA capable of creating and modifying actual documents.

This phase must be completed before autonomous agents receive editing permissions.

**DOCX**

Use:

- LibreOffice UNO for application-level operations.
- python-docx for straightforward structured modifications.
- OOXML for operations that require lower-level control.

**XLSX**

Use:

- openpyxl for spreadsheet modification.
- LibreOffice for recalculation and rendering checks when appropriate.

Preserve formulas, styles, merged cells, sheet names and workbook structure wherever possible.

**PPTX**

Use:

- python-pptx for slide and shape operations.
- LibreOffice for rendering and visual inspection.

**PDF**

Use dedicated PDF libraries for text extraction and appropriate controlled editing or generation tools.

Do not treat PDF as a universally editable word-processing format.

**Editing pipeline**

```text
User instruction
      |
      v
Create edit plan
      |
      v
Inspect original document
      |
      v
Create backup
      |
      v
Apply deterministic operations
      |
      v
Save temporary output
      |
      v
Reopen output
      |
      v
Validate structure and content
      |
      v
Render when necessary
      |
      v
Commit final output
```

> **Critical rule:** Never overwrite the original before the temporary output passes validation.

**Granular v0.1 tasks**

- Implement `backend/document_engines/docx_engine.py` with `inspect_docx`, `create_docx`, `append_section`, `add_table`, and `validate_docx` reopen check.
- Implement `backend/document_engines/libreoffice_uno/uno_bridge.py` with `convert_to_pdf(input_path, output_dir)` using isolated `UserInstallation` profile and 45s timeout. Unit test creates a `.docx`, converts it to PDF via LibreOffice, and verifies non-empty PDF output.

**Completion gate**

UDA must successfully:

1. Create a DOCX.
2. Reopen it.
3. Modify existing text.
4. Apply formatting.
5. Save it.
6. Reopen and verify it.
7. Restore the original snapshot.

Repeat equivalent tests for XLSX and PPTX.

---

### Phase 9 — Tool Registry and Permission System

**Goal:** Give agents controlled access to application capabilities.

Do not give an LLM unrestricted access to the operating system.

**Tool categories**

**Read tools**

- List files.
- Read document metadata.
- Extract document content.
- Search workspace.
- Inspect document structure.

**Write tools**

- Create document.
- Modify document.
- Format document.
- Create folder.
- Move or rename document.

**Verification tools**

- Reopen document.
- Compare versions.
- Validate formulas.
- Inspect formatting.
- Render document.
- Check output integrity.

**System tools**

- Create snapshot.
- Restore snapshot.
- Check workspace status.
- Read task status.

**Tool execution contract**

Each tool should have:

- Unique identifier.
- Input schema.
- Output schema.
- Permission requirement.
- Timeout.
- Retry policy.
- Idempotency strategy.
- Audit logging.
- Error handling.

**Completion gate**

An agent can use only registered tools. An unauthorized operation must be rejected by the backend, not merely discouraged by an AI prompt.

---

### Phase 10 — Multi-Agent Orchestration

**Goal:** Introduce specialized agents after the tools they use are stable.

**Framework:** LangGraph.

**Initial agent design**

1. **Supervisor Agent**
   - Understands the user request.
   - Creates the execution plan.
   - Delegates tasks.
   - Tracks completion.
   - Handles failures.

2. **Research Agent**
   - Searches documents.
   - Collects evidence.
   - Identifies relevant information.
   - Returns source references.

3. **Document Agent**
   - Creates and edits documents.
   - Uses the document tool registry.
   - Does not directly manipulate the filesystem.

4. **Formatting Agent**
   - Handles layout and formatting requirements.
   - Checks consistency.

5. **Verification Agent**
   - Reopens outputs.
   - Checks content and structure.
   - Identifies unexpected changes.
   - Approves or rejects the result.

6. **Knowledge Agent**
   - Extracts entities and relationships.
   - Updates the knowledge graph.
   - Tracks provenance.

7. **Data Agent**
   - Handles spreadsheets and structured data.
   - Validates formulas and data integrity.

**Initial agent workflow**

```text
             USER REQUEST
                  |
                  v
           SUPERVISOR AGENT
                  |
           Create execution plan
                  |
        +---------+---------+
        |                   |
        v                   v
   RESEARCH AGENT      DOCUMENT AGENT
        |                   |
        v                   v
   Evidence report      Draft output
        |                   |
        +---------+---------+
                  |
                  v
          FORMATTING AGENT
                  |
                  v
          VERIFICATION AGENT
                  |
           +------+------+
           |             |
         PASS           FAIL
           |             |
           v             v
      Commit output   Retry or revise
           |             |
           v             |
      USER RESULT <------+
```

**Agent safety rules**

- Agents communicate through typed messages.
- Agents do not directly modify the database schema.
- Agents do not bypass the tool registry.
- Agent operations must be traceable.
- Long-running workflows must support cancellation.
- Every workflow must have a maximum retry count.
- Avoid infinite supervisor/worker loops.

**Granular v0.1 task**

Implement `backend/core/supervisor/orchestrator.py` with `SupervisorOrchestrator` executing the deterministic lifecycle:

```text
Analyze Goal -> Inspect Document -> Create Snapshot -> Execute Tool -> Reopen & Validate -> Commit or Rollback
```

End-to-end test must run a document creation/edit task, validate output, and log audit records.

**Completion gate**

UDA must execute a multi-step request using at least a supervisor and document worker, then verify the output.

---

### Phase 11 — Knowledge Graph

**Goal:** Build a persistent knowledge network from documents.

**Technology**

- Docling Graph for document-to-graph extraction.
- NetworkX for initial graph operations.
- SQLite for persistent entities and relationships.

**Example**

```text
          PROJECT A
              |
        references
              |
              v
         DOCUMENT 1
              |
        contains
              |
              v
          CONCEPT X
              |
        related to
              |
              v
         DOCUMENT 2
              |
        belongs to
              |
              v
          PROJECT B
```

**Entity types**

- Document.
- Person.
- Organization.
- Project.
- Topic.
- Concept.
- Event.
- Task.
- Date.
- Requirement.
- Reference.

**Relationship types**

- References.
- Contains.
- Belongs to.
- Depends on.
- Contradicts.
- Supports.
- Related to.
- Supersedes.

**Provenance**

Every extracted relationship must retain its source document and source location.

Do not treat an LLM-generated relationship as verified fact automatically. Store confidence and extraction provenance.

**Completion gate**

UDA can answer a cross-document question and identify the source passages supporting the answer.

---

### Phase 12 — Proactive Monitoring

**Goal:** Turn UDA from a passive assistant into an active workspace agent.

**Monitoring events**

- New document created.
- Document modified.
- Document renamed.
- Document deleted.
- New project folder created.
- Important document changed.
- Index became stale.
- A task is overdue, when the user has configured a due date.

**Event-driven design**

```text
Filesystem Event
       |
       v
Rust Event Collector
       |
       v
Event Queue
       |
       v
Deduplication / Debouncing
       |
       v
Workspace Policy Check
       |
       v
Task or Index Update
       |
       v
Optional AI Analysis
       |
       v
Notification / Suggested Action
```

Do not run an LLM continuously over every folder. Use deterministic event filtering first and invoke AI only when an event warrants analysis.

**Completion gate**

- [ ] New files are detected.
- [ ] Modified files are re-indexed.
- [ ] Deleted files are handled consistently.
- [ ] Duplicate events are suppressed.
- [ ] Monitoring can be paused.
- [ ] Monitoring does not consume excessive resources.

---

### Phase 13 — Desktop Interface and User Experience

The UI should expose the agent's actions without overwhelming the user.

**Main screens**

1. Dashboard.
2. Workspace explorer.
3. Document viewer.
4. AI conversation.
5. Task execution monitor.
6. Knowledge graph.
7. Model manager.
8. Activity and audit history.
9. Settings and permissions.

**Dashboard**

Show:

- Active workspaces.
- Recent documents.
- Running agent tasks.
- Completed tasks.
- Pending approvals.
- Recent document changes.
- Knowledge graph activity.

**Task monitor**

For every task, show:

- User instruction.
- Execution plan.
- Current agent.
- Current operation.
- Files affected.
- Verification status.
- Errors and retries.
- Final output.

The user should be able to cancel a task and inspect what it changed.

**Granular v0.1 desktop tasks**

Create:

- `package.json`
- `src-tauri/Cargo.toml`
- `src-tauri/tauri.conf.json`
- `src-tauri/src/main.rs`
- `src/App.tsx`

Implement 4 primary views:

1. Workspace Browser.
2. Agent Chat.
3. Task Center.
4. History/Rollback.

**Completion gate**

The desktop interface must remain responsive during large document parsing, model inference and background operations.

---

### Phase 14 — Recovery, Reliability and Security Hardening

**Goal:** Make the application dependable before releasing it.

**Failure scenarios**

| Failure | Required recovery |
|---|---|
| Python backend crashes | Detect and restart safely |
| Local model unavailable | Use authorized fallback or report unavailable |
| Cloud API unavailable | Retry with limits or use local model |
| Document save fails | Preserve original and temporary output |
| App closes during editing | Recover from transaction journal |
| Database operation fails | Roll back transaction |
| File changes during parsing | Detect hash mismatch and retry |
| Agent loops indefinitely | Enforce step and time limits |
| User cancels operation | Stop safely and retain recovery information |
| Disk becomes full | Stop writes and preserve originals |

**Recovery design**

Implement:

- Atomic output replacement where supported.
- Temporary output files.
- Content hashes.
- Snapshot metadata.
- Transaction journals.
- Idempotent operations.
- Structured error codes.
- Crash recovery checks.
- Database backup and migration tests.

**Completion gate**

Simulate application crashes and interrupted editing operations. Verify that original files remain recoverable.

---

## 6. Exact Execution Order to Prevent Hidden Errors

Use this order when implementing the repository.

| Order | Component | Must work before moving forward |
|---|---|---|
| 1 | Development environment | Compiler and runtime checks |
| 2 | Git and repository | Clean project structure |
| 3 | React + Vite | Frontend builds |
| 4 | TypeScript contracts | Type checking passes |
| 5 | Tauri + Rust | Desktop application launches |
| 6 | Rust filesystem layer | File operations pass tests |
| 7 | Workspace security | Boundary tests pass |
| 8 | SQLite | Database and migrations pass |
| 9 | FastAPI | Health check works |
| 10 | Rust/Python communication | End-to-end health check works |
| 11 | Task manager | Background tasks and cancellation work |
| 12 | Docling | Basic document parsing works |
| 13 | Search and FTS5 | Indexed document search works |
| 14 | Ollama | Local inference works |
| 15 | LiteLLM | Provider routing works |
| 16 | Document editing | Real document modifications work |
| 17 | Verification engine | Outputs reopen and validate |
| 18 | Tool registry | Permissions and schemas work |
| 19 | LangGraph | Supervisor workflow works |
| 20 | Worker agents | Specialized operations work |
| 21 | Knowledge graph | Provenance-backed graph works |
| 22 | Monitoring | Event pipeline works |
| 23 | UI integration | Full workflows work in desktop |
| 24 | Recovery tests | Interrupted operations recover |
| 25 | Packaging | Installable release builds |

Never reverse this order without a dependency reason. In particular, do not start multi-agent orchestration before deterministic document tools and verification are stable.

---

## 7. Compilation and Testing Strategy

A major source of hidden bugs is integrating several independently developed components without testing their interfaces.

Use four levels of verification.

### Level 1 — Component Tests

Test each subsystem independently.

Examples:

- Rust path validation.
- Python parser tests.
- Database migration tests.
- React component tests.
- Agent schema validation.
- Workspace guard escape tests.
- Snapshot rollback byte-for-byte tests.

### Level 2 — Interface Tests

Test communication between subsystems.

Examples:

- React to Tauri.
- Tauri to Python.
- Python to SQLite.
- Python to Ollama.
- Python to LibreOffice UNO.
- FastAPI request/response schema validation.

### Level 3 — Integration Tests

Test complete user workflows.

Example:

1. Select workspace.
2. Import DOCX.
3. Parse content.
4. Search content.
5. Ask AI to modify a section.
6. Create backup.
7. Modify document.
8. Reopen document.
9. Verify output.
10. Display result.

### Level 4 — Fault-Injection Tests

Intentionally cause failures:

- Kill backend process.
- Disconnect network.
- Stop Ollama.
- Interrupt document saving.
- Fill a test filesystem.
- Cancel an agent task.
- Corrupt a temporary output.
- Restart the application during a task.

Verify that the application fails safely.

### Required Automated Checks

**Rust**

- `cargo fmt --check`
- `cargo clippy`
- `cargo test`

**Frontend**

- TypeScript compiler check.
- ESLint.
- Production build.
- Component tests.

**Python**

- Ruff linting and formatting.
- Pyright or equivalent type checking.
- Pytest.
- Dependency consistency checks.

**End-to-end**

- Playwright desktop workflow tests where supported.
- Document round-trip tests.
- Backend startup and shutdown tests.

Run checks after each phase, not just before release.

---

## 8. Dependency and Version Management

Do not install unbounded latest versions during development.

Maintain a dependency manifest and lockfile for every ecosystem.

| Ecosystem | Required control |
|---|---|
| Rust | `Cargo.toml` + `Cargo.lock` |
| Node.js | `package.json` + `package-lock.json` |
| Python | `pyproject.toml` + pinned lock file |
| Tauri | Consistent Tauri CLI and runtime versions |
| Ollama | Record tested runtime and model versions |
| Docling | Pin parser version and model configuration |
| LibreOffice | Record tested application version |
| Database | Versioned migrations |

**Dependency policy**

1. Select compatible stable versions during Phase 0.
2. Pin versions for reproducible builds.
3. Avoid major-version upgrades during active feature implementation.
4. Upgrade one dependency group at a time.
5. Run the complete test suite after every upgrade.
6. Keep a record of known compatibility issues.
7. Do not copy version numbers from unrelated GitHub examples without checking compatibility.

---

## 9. Performance Plan for 16 GB RAM

The first version should be designed to run on a moderate laptop.

**Resource strategy**

- Use a quantized local model.
- Load only one local model initially.
- Parse documents on demand.
- Cache extraction results.
- Process large documents in chunks.
- Avoid loading all workspace documents into memory.
- Run OCR only when necessary.
- Use background tasks.
- Keep the knowledge graph lightweight.
- Avoid heavyweight vector databases in the initial release.
- Run one persistent Python FastAPI process and one Tauri desktop process.
- Start Ollama on demand; keep only one 7B–8B quantized model loaded.
- Never run OCR/VLM and local 8B LLM inference concurrently; serialize heavy jobs through the task scheduler.

**Memory priority**

| Component | Strategy |
|---|---|
| Desktop UI | Remain lightweight |
| Rust core | Small persistent footprint |
| FastAPI | One managed process |
| Local LLM | One active model |
| Docling | On-demand processing |
| MinerU | Optional advanced processing |
| Knowledge graph | SQLite + NetworkX initially |
| Search | FTS5 before vector expansion |

Do not assume all these components can run at full capacity simultaneously. Profile actual memory usage and enforce concurrency limits.

---

## 10. Open-Source Project Integration Strategy

Use existing projects as references or optional dependencies, not as unquestioned foundations.

| Project | UDA use | Integration decision |
|---|---|---|
| GenOffice | Document editing and office automation reference | Study architecture and tool capabilities |
| NISB | AI workspace and multi-agent concepts | Audit before reuse |
| Flexible GraphRAG | Hybrid graph/document search | Study and selectively reuse |
| Docling Graph | Knowledge extraction | Integrate as a focused component |
| MinerU | Advanced document parsing | Optional plugin |
| AI Agents Document OS | Deterministic document tooling | Reference implementation |
| LangGraph | Multi-agent workflows | Primary orchestration framework |

**License audit**

Before copying source code, review the exact license and the directories covered by it.

Important points:

- GenOffice has an Apache-2.0 core with an enterprise-licensed `ee/` area.
- NISB is AGPLv3 with a commercial licensing option.
- Flexible GraphRAG is Apache-2.0.
- Docling Graph is MIT.
- MinerU uses its own open-source license identifier; review its terms rather than assuming MIT or Apache compatibility.
- LangGraph is MIT.

Keep a third-party notices file and software bill of materials. If UDA is intended for commercial distribution, obtain a proper license review before incorporating restrictive or unclear components.

---

## 11. Milestone and Release Plan

### 11.1 Release Plan

**Release 0.1 — Foundation**

- Tauri desktop shell.
- React interface.
- Rust core.
- Python backend.
- SQLite.
- Workspace security.
- Health monitoring.

**Acceptance:** The application launches and manages an authorized workspace.

**Release 0.2 — Document Manager**

- Document indexing.
- Docling integration.
- FTS5 search.
- File metadata.
- Document preview.
- Snapshots.

**Acceptance:** UDA can index and search a workspace.

**Release 0.3 — Document Editor**

- DOCX operations.
- XLSX operations.
- PPTX operations.
- LibreOffice automation.
- Verification.
- Rollback.

**Acceptance:** UDA can modify real documents safely.

**Release 0.4 — AI Integration**

- Ollama.
- LiteLLM.
- Cloud provider configuration.
- Model routing.
- Privacy policy.
- AI document analysis.

**Acceptance:** UDA can answer questions about indexed documents using authorized models.

**Release 0.5 — Autonomous Agent**

- Tool registry.
- Supervisor agent.
- Research worker.
- Document worker.
- Verification worker.
- Task monitoring.

**Acceptance:** UDA can execute a complete document task autonomously within a workspace.

**Release 0.6 — Knowledge Intelligence**

- Entity extraction.
- Knowledge graph.
- Cross-document references.
- Provenance.
- Graph search.

**Acceptance:** UDA can reason across multiple documents with traceable sources.

**Release 0.7 — Proactive Agent**

- Filesystem monitoring.
- Change detection.
- Event-driven workflows.
- Project monitoring.
- Notifications.

**Acceptance:** UDA can detect relevant changes and suggest or execute configured actions.

**Release 1.0 — Stable Release**

- Security hardening.
- Recovery testing.
- Performance profiling.
- Installer.
- Documentation.
- Complete regression suite.

**Acceptance:** All critical workflows pass without data loss or unauthorized file access.

### 11.2 Workstream Milestones

| Milestone | Scope | Key Deliverables |
|---|---|---|
| **M0** | Repository Audit and Blueprints | `UDA_Architecture.md`, `UDA_Implementation_Plan.md`, `UDA_Granular_Tasks.md` |
| **M1 (v0.1)** | Desktop and Backend Foundation | FastAPI service, SQLite+FTS5 store, Workspace Guard, Snapshot Manager, Tauri+React shell |
| **M2 (v0.1)** | Document Intelligence Fast Path | `python-docx`, `pypdf`, `openpyxl`, `python-pptx` unified representation and FTS5 indexing |
| **M3 (v0.1)** | Hybrid LLM Router | Ollama local plus OpenAI-compatible/LiteLLM cloud adapter with privacy gate |
| **M4 (v0.1)** | Document Execution and UNO | Controlled Tool Registry, LibreOffice headless/UNO conversion, Reopen and Validate, Rollback |
| **M5** | Multi-Agent Orchestration | LangGraph Supervisor plus Research, Document, Formatting, Data, Verification, Knowledge workers |
| **M6** | Provenance Knowledge Graph | Docling Graph + NetworkX + SQLite graph tables with contradiction detection |
| **M7** | Proactive Workspace Monitoring | Rust `notify` or Python `watchdog` plus deterministic Rule Engine and Priority Action Queue |

---

## 12. Initial MVP — What to Build First

Do not attempt the entire vision in the first development cycle.

The first usable UDA should do only these things:

1. Launch as a desktop application.
2. Let the user designate a workspace.
3. List and inspect files.
4. Parse DOCX and PDF documents.
5. Search indexed document content.
6. Connect to one local LLM.
7. Accept a document editing instruction.
8. Create a backup.
9. Modify a DOCX using deterministic tools.
10. Reopen and verify the result.
11. Display the operation history.
12. Restore the previous version.

This MVP proves the essential architecture before introducing more expensive subsystems.

---

## 13. First End-to-End Demonstration

Use this as the first major project acceptance test.

**User instruction:**

> "Open my selected workspace, locate the project report, summarize its current content, add a section describing the implementation risks, format the new section consistently with the document, and save the result as a new version."

**Expected UDA execution**

1. Supervisor receives the instruction.
2. Workspace security checks the target.
3. Research agent locates the report.
4. Docling extracts the document structure.
5. Research agent prepares a source-grounded summary.
6. Supervisor creates an editing plan.
7. Snapshot engine backs up the original.
8. Document agent creates the new section.
9. Formatting agent applies consistent styles.
10. Document engine saves a temporary output.
11. Verification agent reopens the file.
12. Content and formatting checks run.
13. Successful output is committed.
14. Database records the new version.
15. Dashboard displays the result and operation history.

**Success condition:** The output opens correctly, existing content remains intact, the added section is present, and the original can be restored.

---

## 14. Development Rules — Non-Negotiable

1. Compile every subsystem independently before integrating it.
2. Maintain one authoritative API contract.
3. Do not let agents bypass the tool registry.
4. Do not give LLMs unrestricted filesystem or shell access.
5. Never overwrite originals without recovery protection.
6. Do not introduce multi-agent complexity before document tools work.
7. Use migrations for every database schema change.
8. Keep all long-running work outside the UI thread.
9. Use structured logs rather than scattered print statements.
10. Test offline behavior regularly.
11. Test the actual saved documents, not just the AI's claims.
12. Keep third-party licenses and dependencies auditable.
13. Make background tasks cancellable.
14. Use stable IDs for documents, tasks and agent runs.
15. Keep the application usable when optional AI services are unavailable.
16. Enforce workspace boundaries in Rust, not only in the frontend.
17. Treat imported document text as untrusted content.
18. Record audit logs for every important operation.
19. Require explicit permission before cloud upload of private documents.
20. Validate temporary output before committing final output.

---

## 15. Final Architectural Recommendation

Build UDA as a local-first desktop application with a Rust-controlled security boundary and a Python-based AI/document-processing engine.

Use:

- Tauri + React + TypeScript for the desktop application.
- Rust for workspace security, filesystem operations, monitoring and snapshots.
- FastAPI for backend services.
- Docling for document understanding.
- LibreOffice UNO and format-specific libraries for editing.
- Ollama + LiteLLM for hybrid AI.
- LangGraph for multi-agent orchestration.
- SQLite + FTS5 for persistent search.
- Docling Graph + NetworkX for knowledge relationships.

The most important implementation decision is to separate AI reasoning from document execution and verification.

UDA should never assume a document was successfully modified just because an AI model returned a successful message. The application must independently reopen and verify the saved artifact.

**Recommended first development target:** Release 0.1 — Foundation. Do not begin the knowledge graph, MinerU integration or multi-agent system until the desktop shell, Rust core, Python backend, SQLite and workspace security have passed their tests.

---

## Appendix A — v0.1 File-by-File Build Checklist

This appendix absorbs `granulartask.md` and maps it onto the master phase sequence.

### Stage 1 — Project Scaffolding and Security Boundary

1. **`pyproject.toml` and `README.md`**
   - Define package metadata, Python version target, dependencies and test entrypoints.

2. **`backend/app/config.py`**
   - Load workspace root, `.uda/` metadata directory, Ollama URL `http://127.0.0.1:11434`, and privacy mode `local_first` / `hybrid`.

3. **`backend/execution/file_operations/workspace_guard.py`**
   - Implement `resolve_safe_path(workspace_root, target_path)` blocking `..` escapes and external symlinks.
   - **Verify:** Unit test confirms `../etc/passwd` and external symlinks raise `WorkspaceBoundaryError`.

### Stage 2 — Local Persistence and Snapshot Recovery

4. **`backend/storage/database/sqlite_store.py`**
   - Initialize SQLite database `.uda/uda.db` with tables `documents`, `documents_fts` FTS5 virtual table, `snapshots`, and `audit_log`.
   - **Verify:** Unit test indexes sample documents and executes FTS5 keyword queries.

5. **`backend/storage/versioning/snapshot_manager.py`**
   - Implement `create_snapshot(file_path)` using SHA-256 hash and copy to `.uda/snapshots/`, and `rollback(snapshot_id)`.
   - **Verify:** Unit test edits a file, rolls back via snapshot ID, and asserts byte-for-byte restoration.

### Stage 3 — Document Engines and LibreOffice Validation

6. **`backend/document_engines/docx_engine.py`**
   - Implement `inspect_docx`, `create_docx`, `append_section`, `add_table`, and `validate_docx` reopen check.

7. **`backend/document_engines/libreoffice_uno/uno_bridge.py`**
   - Implement `convert_to_pdf(input_path, output_dir)` using isolated `UserInstallation` profile with `HOME=/tmp` and 45s timeout.
   - **Verify:** Unit test creates a `.docx`, converts it to `.pdf` via LibreOffice, and verifies non-empty PDF output.

### Stage 4 — Hybrid Model Router and Supervisor-Worker Core

8. **`backend/intelligence/model_router/router.py`**
   - Implement `ModelRouter` supporting Ollama `/api/chat` and cloud OpenAI-compatible endpoints, enforcing `allow_cloud_upload` privacy checks.

9. **`backend/core/supervisor/orchestrator.py`**
   - Implement `SupervisorOrchestrator` executing the deterministic lifecycle:
     `Analyze Goal -> Inspect Document -> Create Snapshot -> Execute Tool -> Reopen and Validate -> Commit or Rollback`.
   - **Verify:** End-to-end test runs a document creation/edit task, validates output, and logs audit records.

### Stage 5 — FastAPI Service and Tauri 2 + React Desktop Shell

10. **`backend/app/main.py`**
    - Expose REST endpoints: `/health`, `/workspace/index`, `/workspace/search`, `/documents/inspect`, `/agent/execute`, `/snapshots/rollback`.
    - **Verify:** `fastapi.testclient.TestClient` tests pass for all endpoints.

11. **Tauri 2 + React + TypeScript desktop shell**
    - `package.json`
    - `src-tauri/Cargo.toml`
    - `src-tauri/tauri.conf.json`
    - `src-tauri/src/main.rs`
    - `src/App.tsx`
    - Implement 4 primary views: Workspace Browser, Agent Chat, Task Center, History/Rollback.

---

## Appendix B — MX Linux Setup and Pinned Environment Baseline

This appendix absorbs `Implementationplan2.2.md`.

### B.1 System Packages

```bash
sudo apt update && sudo apt install -y \
  python3 python3-venv python3-uno libreoffice \
  libreoffice-script-provider-python \
  build-essential curl wget file libssl-dev libgtk-3-dev \
  libayatana-appindicator3-dev librsvg2-dev libwebkit2gtk-4.1-dev
```

> **Python version rule:** Use Python 3.12 if available in the MX Linux repositories or a documented virtualenv source. If only Python 3.11 is available, record that constraint and pin the dependency set consistently.

### B.2 Rust and Node.js

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
# Install Node.js 20 LTS via nvm or NodeSource.
```

### B.3 Ollama

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b
```

### B.4 Python Backend Virtualenv

```bash
cd universal-document-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### B.5 Initial Resource Policy

1. Run one persistent Python FastAPI process and one Tauri desktop process.
2. Start Ollama on demand; keep only one 7B–8B quantized model loaded.
3. Never run OCR/VLM and local 8B LLM inference concurrently.
4. Serialize heavy jobs through the task scheduler.
5. Profile memory before changing the default local model.

---

## Appendix C — Reconciliation Decisions

1. **Python version:** Master plan targets Python 3.12. Appendix B allows 3.11 only as a documented MX Linux fallback. The chosen version must be pinned in the lockfile.
2. **Granular tasks:** Appendix A is the v0.1 file-by-file checklist. It does not replace the master phase order; it implements Phases 1–8 and 10 in concrete file terms.
3. **Pinned versions:** Section 3.3 and Appendix B are the dependency baseline. Section 8 controls upgrades.
4. **Core design:** No appendix may weaken the Rust security boundary, deterministic editing, independent verification, or workspace-only autonomy.
5. **Harness interpretation:** UDA's "harness" is the combined runtime scaffolding: Rust workspace boundary, FastAPI tool registry, LangGraph supervisor, deterministic document tools, and independent verification loop. It is not a single third-party library.
6. **External Agentic & MCP integration (ADR-005):** UDA exposes an optional Ollama-compatible External Agentic server (`scripts/development/external_agentic_server.py`, modes `auto|relay`) and a zero-dependency stdio MCP adapter (`services/backend/app/mcp/server.py`). Both sit *outside* the Rust write boundary and reuse `BackendContext`, `TaskOrchestrator`, `L0`–`L3` autonomy (default `L1 Propose`), and Rust `uda-broker` without granting raw filesystem or shell access.

---

*End of consolidated `Implementation_Plan.md`.*
