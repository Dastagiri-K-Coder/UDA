from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

from app.config.settings import ChangeBudget
from app.documents.docx_ooxml import InspectedDocument, inspect_docx


class VerificationError(RuntimeError):
    """Raised when deterministic post-edit verification invariants fail."""


@dataclass(frozen=True)
class VerificationReport:
    passed: bool
    checks: list[str]
    failures: list[str]
    libreoffice_pdf_bytes: int | None = None


def verify_staged_docx(
    *,
    original_doc: InspectedDocument,
    staged_docx: Path,
    ops: list[dict[str, Any]],
    apply_stats: dict[str, Any],
    budget: ChangeBudget,
    verify_libreoffice_render: bool = False,
    libreoffice_bin: str = "soffice",
    libreoffice_timeout_sec: int = 45,
) -> VerificationReport:
    """Run S-12 deterministic verification invariants and S-14 change budget checks."""
    checks: list[str] = []
    failures: list[str] = []

    # 1. Opens cleanly
    try:
        staged = inspect_docx(staged_docx, relative_path=original_doc.relative_path)
        checks.append("opens_cleanly: ok")
    except Exception as exc:
        failures.append(f"opens_cleanly: {exc}")
        return VerificationReport(passed=False, checks=checks, failures=failures)

    # 2. Change budget (S-14)
    deleted_ids = set(apply_stats.get("deleted_para_ids", []))
    modified_ids = set(apply_stats.get("modified_para_ids", []))
    if len(deleted_ids) > budget.max_blocks_deleted:
        failures.append(
            f"change_budget_deleted: deleted {len(deleted_ids)} > max {budget.max_blocks_deleted}"
        )
    else:
        checks.append("change_budget_deleted: ok")

    orig_count = max(len(original_doc.paragraphs), 1)
    touched_ratio = (len(modified_ids) + len(deleted_ids)) / orig_count
    if touched_ratio > budget.max_blocks_modified_ratio:
        failures.append(
            f"change_budget_modified_ratio: {touched_ratio:.2f} > max {budget.max_blocks_modified_ratio:.2f}"
        )
    else:
        checks.append("change_budget_modified_ratio: ok")

    # 3. Preservation invariant: every non-targeted original paragraph must still exist in order with identical hash.
    untouched_expected = [
        p.text_hash
        for p in original_doc.paragraphs
        if p.para_id not in modified_ids and p.para_id not in deleted_ids
    ]
    staged_hashes = [p.text_hash for p in staged.paragraphs]
    it = iter(staged_hashes)
    preserved = all(h in it for h in untouched_expected)
    if not preserved:
        failures.append("preservation_invariant: one or more untouched paragraphs were altered or lost")
    else:
        checks.append("preservation_invariant: ok")

    # 4. Expected change invariant per op
    staged_texts = [p.text for p in staged.paragraphs]
    all_staged_text = "\n".join(staged_texts)
    for idx, op_obj in enumerate(ops):
        op = op_obj["op"]
        if op in ("append_section", "insert_section_after"):
            heading = op_obj["heading"]
            if not any(t.strip() == heading.strip() for t in staged_texts):
                failures.append(f"expected_change[{idx}]: missing heading {heading!r}")
            for blk in op_obj["blocks"]:
                if blk["type"] == "paragraph" and blk["text"] not in all_staged_text:
                    failures.append(f"expected_change[{idx}]: missing paragraph text")
                elif blk["type"] == "bullets":
                    for item in blk["items"]:
                        if item not in all_staged_text:
                            failures.append(f"expected_change[{idx}]: missing bullet item {item!r}")
        elif op == "replace_text":
            if op_obj["replace"] and op_obj["replace"] not in all_staged_text:
                failures.append(f"expected_change[{idx}]: replacement text not found")
        elif op == "replace_paragraph":
            if op_obj["text"] not in staged_texts:
                failures.append(f"expected_change[{idx}]: replaced paragraph text not found")
        elif op == "add_table":
            if staged.table_count <= original_doc.table_count:
                failures.append(f"expected_change[{idx}]: table count did not increase")
    if not any(f.startswith("expected_change") for f in failures):
        checks.append("expected_changes: ok")

    # 5. Optional LibreOffice CLI render validation (S-21)
    pdf_bytes: int | None = None
    if verify_libreoffice_render:
        if not shutil.which(libreoffice_bin):
            failures.append(f"libreoffice_render: binary not found ({libreoffice_bin})")
        else:
            with tempfile.TemporaryDirectory(prefix="uda_lo_verify_") as tmp_dir:
                tmp_path = Path(tmp_dir)
                profile_dir = tmp_path / "profile"
                out_dir = tmp_path / "out"
                out_dir.mkdir()
                env = os.environ.copy()
                env["HOME"] = "/tmp"
                proc = subprocess.run(
                    [
                        libreoffice_bin,
                        "--headless",
                        "--norestore",
                        "--nofirststartwizard",
                        f"-env:UserInstallation=file://{profile_dir}",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(out_dir),
                        str(staged_docx),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=libreoffice_timeout_sec,
                    env=env,
                    check=False,
                )
                pdf_files = list(out_dir.glob("*.pdf"))
                if proc.returncode != 0 or not pdf_files or pdf_files[0].stat().st_size == 0:
                    failures.append(
                        f"libreoffice_render: failed (rc={proc.returncode}, stderr={proc.stderr.strip()})"
                    )
                else:
                    pdf_bytes = pdf_files[0].stat().st_size
                    checks.append(f"libreoffice_render: ok ({pdf_bytes} bytes)")

    return VerificationReport(
        passed=len(failures) == 0,
        checks=checks,
        failures=failures,
        libreoffice_pdf_bytes=pdf_bytes,
    )
