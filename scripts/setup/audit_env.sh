#!/usr/bin/env bash
set -euo pipefail

echo "=== UDA Phase 0 Environment Audit ==="
echo "Date: $(date -Iseconds)"
echo "Kernel: $(uname -srm)"
if [[ -f /etc/os-release ]]; then
  . /etc/os-release
  echo "OS: ${PRETTY_NAME:-unknown}"
fi

echo ""
echo "--- Memory & Disk ---"
free -h | awk 'NR<=2{print}'
df -h . | awk 'NR<=2{print}'

echo ""
echo "--- Toolchains ---"
check_cmd() {
  local name="$1"
  if command -v "$name" >/dev/null 2>&1; then
    printf "OK   %-14s %s\n" "$name" "$(command -v "$name")"
  else
    printf "MISS %-14s not found on PATH\n" "$name"
  fi
}

check_cmd rustc
check_cmd cargo
check_cmd git
check_cmd sqlite3
check_cmd soffice
check_cmd uv
check_cmd node
check_cmd npm
check_cmd ollama

if command -v rustc >/dev/null 2>&1; then
  echo "rustc version: $(rustc --version)"
fi

echo ""
echo "--- Python ---"
if [[ -x "${HOME}/.pyenv/versions/3.12.13/bin/python" ]]; then
  echo "OK   python3.12     $("${HOME}/.pyenv/versions/3.12.13/bin/python" --version)"
elif command -v python3.12 >/dev/null 2>&1; then
  echo "OK   python3.12     $(python3.12 --version)"
else
  echo "WARN python3.12     not found; system python3 is $(python3 --version 2>&1)"
fi

python3 - <<'PY'
import sqlite3
conn = sqlite3.connect(":memory:")
conn.execute("CREATE VIRTUAL TABLE fts_check USING fts5(content)")
print(f"OK   sqlite3+fts5   sqlite {sqlite3.sqlite_version}")
PY

echo ""
echo "--- LibreOffice CLI ---"
if command -v soffice >/dev/null 2>&1; then
  HOME=/tmp soffice --headless --norestore --nofirststartwizard \
    -env:UserInstallation=file:///tmp/uda-lo-audit --version || true
fi

echo ""
echo "--- Tauri Linux System Libraries ---"
for pkg in webkit2gtk-4.1 gtk+-3.0; do
  if pkg-config --exists "$pkg" 2>/dev/null; then
    printf "OK   %-14s %s\n" "$pkg" "$(pkg-config --modversion "$pkg")"
  else
    printf "MISS %-14s pkg-config not found\n" "$pkg"
  fi
done
