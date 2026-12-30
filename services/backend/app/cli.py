from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import uuid

from app.config.settings import ChangeBudget
from app.core.rust_broker import RustBrokerClient
from app.core.workspace_guard import resolve_safe_path
from app.database.sqlite_store import SQLiteStore
from app.documents.docx_ooxml import apply_ops_to_staging, inspect_docx
from app.documents.indexer import index_workspace
from app.documents.verifier import verify_staged_docx
from app.schemas.edit_ops import EditPlan


def cmd_apply(args: argparse.Namespace) -> int:
    ws_root = Path(args.workspace).resolve()
    plan_data = json.loads(Path(args.ops_file).read_text(encoding="utf-8"))
    plan = EditPlan.from_dict(plan_data)

    target_abs = resolve_safe_path(ws_root, plan.target.relative_path)
    original_doc = inspect_docx(target_abs, relative_path=plan.target.relative_path)
    if original_doc.sha256 != plan.target.base_hash:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "base_hash_mismatch",
                    "expected": plan.target.base_hash,
                    "actual": original_doc.sha256,
                }
            ),
            file=sys.stderr,
        )
        return 2

    staging_rel = "output.docx"
    staging_abs = ws_root / ".uda" / "staging" / plan.task_id / staging_rel
    stats = apply_ops_to_staging(target_abs, staging_abs, plan.ops)

    report = verify_staged_docx(
        original_doc=original_doc,
        staged_docx=staging_abs,
        ops=plan.ops,
        apply_stats=stats,
        budget=ChangeBudget(),
        verify_libreoffice_render=args.render_pdf,
    )
    if not report.passed:
        print(json.dumps({"ok": False, "verification": report.__dict__}), file=sys.stderr)
        return 3

    broker = RustBrokerClient()
    commit = broker.commit_staged_file(
        task_id=plan.task_id,
        workspace_root=ws_root,
        target_relative_path=plan.target.relative_path,
        staging_relative_path=staging_rel,
        expected_base_hash=plan.target.base_hash,
        allow_create=False,
    )
    print(
        json.dumps(
            {
                "ok": True,
                "commit": commit.__dict__,
                "verification": report.__dict__,
            },
            indent=2,
        )
    )
    return 0


def cmd_index(args: argparse.Namespace) -> int:
    ws_root = Path(args.workspace).resolve()
    store = SQLiteStore(ws_root / ".uda" / "uda.db")
    try:
        store.apply_migrations()
        row = store._conn.execute(
            "SELECT id FROM workspaces WHERE root_path = ?", (str(ws_root),)
        ).fetchone()
        ws_id = row["id"] if row else f"ws_{uuid.uuid4().hex[:10]}"
        if not row:
            store.upsert_workspace(ws_id, ws_root.name, str(ws_root))
        summary = index_workspace(ws_root, ws_id, store)
        print(json.dumps(summary.__dict__, indent=2))
        return 0
    finally:
        store.close()


def cmd_search(args: argparse.Namespace) -> int:
    ws_root = Path(args.workspace).resolve()
    store = SQLiteStore(ws_root / ".uda" / "uda.db")
    try:
        store.apply_migrations()
        hits = store.search_fts(args.query, limit=args.limit)
        print(json.dumps([h.__dict__ for h in hits], indent=2))
        return 0
    finally:
        store.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uda", description="UDA headless CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_apply = sub.add_parser("apply", help="Apply a validated edit-ops JSON plan to a DOCX")
    p_apply.add_argument("--workspace", required=True)
    p_apply.add_argument("--ops-file", required=True)
    p_apply.add_argument("--render-pdf", action="store_true")
    p_apply.set_defaults(func=cmd_apply)

    p_index = sub.add_parser("index", help="Index all supported documents in workspace")
    p_index.add_argument("--workspace", required=True)
    p_index.set_defaults(func=cmd_index)

    p_search = sub.add_parser("search", help="Search workspace FTS5 index")
    p_search.add_argument("--workspace", required=True)
    p_search.add_argument("query")
    p_search.add_argument("--limit", type=int, default=10)
    p_search.set_defaults(func=cmd_search)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
