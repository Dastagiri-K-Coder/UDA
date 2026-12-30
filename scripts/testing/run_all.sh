#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MANIFEST="${ROOT_DIR}/apps/desktop/src-tauri/Cargo.toml"

PY_BIN="${HOME}/.pyenv/versions/3.12.13/bin/python"
if [[ ! -x "${PY_BIN}" ]]; then
  PY_BIN="$(command -v python3)"
fi

echo "=== 1. Seed Golden Document Corpus (S-26) ==="
"${PY_BIN}" "${ROOT_DIR}/scripts/testing/seed_corpus.py"

echo ""
echo "=== 2. Rust clippy & unit/integration tests (builds uda-broker & tests supervisor) ==="
cargo clippy --offline --manifest-path "${MANIFEST}" --all-targets -- -D warnings
cargo test --offline --manifest-path "${MANIFEST}"

echo ""
echo "=== 3. Python 3.12 backend test suite (S1-S5) ==="
"${PY_BIN}" -m unittest discover -s "${ROOT_DIR}/services/backend/tests" -p "test_*.py" -v

echo ""
echo "=== 4. S0 Sidecar Packaging Spike & S6 Resource Benchmark ==="
"${PY_BIN}" "${ROOT_DIR}/scripts/packaging/sidecar_spike.py"
"${PY_BIN}" "${ROOT_DIR}/scripts/testing/benchmark_budget.py"
