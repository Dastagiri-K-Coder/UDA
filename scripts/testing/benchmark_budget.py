#!/usr/bin/env python3
"""Slice S6 Resource Budget & Indexing Throughput Benchmark (S-25)."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "services" / "backend"))

from app.api.server import check_prerequisites
from app.database.sqlite_store import SQLiteStore
from app.documents.indexer import index_workspace


def run_benchmark() -> dict:
    corpus_dir = REPO_ROOT / "tests" / "corpus" / "generated"
    if not corpus_dir.is_dir():
        raise RuntimeError("Run scripts/testing/seed_corpus.py first")

    with tempfile.TemporaryDirectory(prefix="uda_bench_") as td:
        ws = Path(td)
        for item in corpus_dir.iterdir():
            if item.is_file() and item.name != "manifest.json":
                shutil.copy2(item, ws / item.name)

        store = SQLiteStore(ws / ".uda" / "uda.db")
        store.apply_migrations()
        store.upsert_workspace("ws_bench", "bench", str(ws))

        t0 = time.perf_counter()
        summary = index_workspace(ws, "ws_bench", store)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        store.close()

    return {
        "prerequisites": check_prerequisites(),
        "corpus_indexed_files": summary.indexed_files,
        "corpus_expected_errors": len(summary.errors),
        "index_elapsed_ms": round(elapsed_ms, 2),
        "within_2min_target": elapsed_ms < 120_000.0,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
