# Environment Baseline (Phase 0 Audit)

Recorded on **2026-12-16** on the target development machine.

| Component | Status | Observed Version / Details | Notes |
|---|---|---|---|
| OS / Kernel | OK | Debian GNU/Linux 13 (trixie), Liquorix `7.3.8-1-liquorix-amd64` (`7.3-10mx25ahs`) | x86_64 |
| Memory / Swap | OK | 14 GiB RAM, 18 GiB swap | Fits 16 GB RAM budget policy |
| Disk | OK | 200 GiB available on repo partition | |
| Rust / Cargo | OK | `rustc 1.95.0`, `cargo 1.95.0` | Stable toolchain ready |
| Tauri System Deps | OK | `webkit2gtk-4.1` `2.54.3`, `gtk+-3.0` `3.24.49`, `libayatana-appindicator3-dev` | Installed |
| Python | OK | `3.12.13` via pyenv (`~/.pyenv/versions/3.12.13/bin/python`), system `3.13.5` | Use Python 3.12.13 for backend `.venv` |
| SQLite + FTS5 | OK | `3.46.1` with FTS5 enabled | Verified |
| LibreOffice CLI | OK | `LibreOffice 26.8.3.1` (`/usr/bin/soffice`) | Headless CLI works; `python3-uno` not installed (validates ADR-004 CLI-first) |
| Git / uv | OK | `/usr/bin/git`, `uv` (user local bin) | |
| Node.js / npm | MISSING | Not installed on PATH | Required before building React/Vite desktop UI (Slice S4) |
| Ollama | MISSING | Not installed on PATH | Required before local LLM integration (Slice S3) |
