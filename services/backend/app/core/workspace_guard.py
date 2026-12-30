from __future__ import annotations

import os
from pathlib import Path, PurePosixPath


class WorkspaceBoundaryError(PermissionError):
    """Raised when a requested path escapes the authorized workspace boundary."""


def canonicalize_workspace_root(workspace_root: Path | str) -> Path:
    root = Path(workspace_root)
    if not root.exists() or not root.is_dir():
        raise WorkspaceBoundaryError(f"Workspace root does not exist or is not a directory: {root}")
    return root.resolve(strict=True)


def _lexical_normalize_raw(path: Path) -> Path:
    parts: list[str] = []
    anchor = path.anchor
    for part in path.parts:
        if part == anchor or part == ".":
            continue
        if part == "..":
            if parts and parts[-1] != "..":
                parts.pop()
            elif not anchor:
                parts.append("..")
        else:
            parts.append(part)
    if anchor:
        return Path(anchor, *parts)
    return Path(*parts) if parts else Path(".")


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def resolve_safe_path(
    workspace_root: Path | str,
    target_path: Path | str,
    *,
    allow_internal_uda: bool = False,
) -> Path:
    """Resolve `target_path` strictly inside `workspace_root`.

    Mirrors Rust `uda_core::security::resolve_safe_path`:
    - Rejects empty paths and NUL bytes.
    - Rejects `..` traversal and absolute paths outside `workspace_root`.
    - Rejects direct, intermediate, and dangling symlinks pointing outside `workspace_root`.
    - Rejects `.uda/` internal metadata paths unless `allow_internal_uda=True`.
    """
    canon_root = canonicalize_workspace_root(workspace_root)

    raw_str = str(target_path)
    if not raw_str or "\x00" in raw_str:
        raise WorkspaceBoundaryError("Empty or NUL-containing path is rejected")

    t_path = Path(raw_str)
    candidate = t_path if t_path.is_absolute() else (canon_root / t_path)
    normalized = _lexical_normalize_raw(candidate)

    if not _is_within(normalized, canon_root):
        raise WorkspaceBoundaryError(f"Path escapes workspace boundary: {target_path}")

    rel = normalized.relative_to(canon_root)
    if not allow_internal_uda and rel.parts and rel.parts[0] == ".uda":
        raise WorkspaceBoundaryError(f"Access to .uda metadata is denied: {target_path}")

    current = canon_root
    for segment in rel.parts:
        current = current / segment
        if os.path.lexists(current):
            if current.is_symlink():
                link_target = Path(os.readlink(current))
                resolved_link = (
                    link_target if link_target.is_absolute() else (current.parent / link_target)
                )
                try:
                    canon_target = resolved_link.resolve(strict=True)
                except OSError as exc:
                    raise WorkspaceBoundaryError(
                        f"Dangling or unresolvable symlink rejected: {current}"
                    ) from exc
                if not _is_within(canon_target, canon_root):
                    raise WorkspaceBoundaryError(
                        f"Symlink escapes workspace boundary: {current} -> {canon_target}"
                    )
                current = canon_target

    # Verify deepest existing ancestor is still inside canon_root
    existing = current
    while not existing.exists():
        if existing == existing.parent:
            raise WorkspaceBoundaryError(f"Path resolution failed: {target_path}")
        existing = existing.parent
    canon_existing = existing.resolve(strict=True)
    if not _is_within(canon_existing, canon_root):
        raise WorkspaceBoundaryError(f"Resolved ancestor escapes workspace boundary: {target_path}")

    if not allow_internal_uda:
        try:
            final_rel = current.relative_to(canon_root)
            if final_rel.parts and final_rel.parts[0] == ".uda":
                raise WorkspaceBoundaryError(f"Access to .uda metadata is denied: {target_path}")
        except ValueError as exc:
            raise WorkspaceBoundaryError(f"Path escapes workspace boundary: {target_path}") from exc

    return current


def normalize_relative_posix(workspace_root: Path, resolved_path: Path) -> str:
    return PurePosixPath(resolved_path.relative_to(workspace_root).as_posix()).as_posix()
