from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any


class EditSchemaError(ValueError):
    """Raised when an edit plan fails S-10 structured schema validation."""


TASK_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
SUPPORTED_OPS = frozenset(
    {
        "insert_section_after",
        "append_section",
        "replace_text",
        "replace_paragraph",
        "add_table",
        "apply_style",
        "delete_block",
    }
)


@dataclass(frozen=True)
class EditTarget:
    relative_path: str
    base_hash: str
    file_id: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EditTarget:
        if not isinstance(data, dict):
            raise EditSchemaError("target must be an object")
        rel = data.get("relative_path")
        base_hash = data.get("base_hash")
        if not isinstance(rel, str) or not rel:
            raise EditSchemaError("target.relative_path must be a non-empty string")
        if not isinstance(base_hash, str) or len(base_hash) < 8:
            raise EditSchemaError("target.base_hash must be a hash string (>= 8 chars)")
        file_id = data.get("file_id")
        if file_id is not None and not isinstance(file_id, str):
            raise EditSchemaError("target.file_id must be a string if provided")
        return cls(relative_path=rel, base_hash=base_hash, file_id=file_id)


@dataclass(frozen=True)
class HeadingAnchor:
    heading: str
    occurrence: int = 1

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HeadingAnchor:
        if not isinstance(data, dict):
            raise EditSchemaError("heading anchor must be an object")
        heading = data.get("heading")
        occurrence = data.get("occurrence", 1)
        if not isinstance(heading, str) or not heading:
            raise EditSchemaError("anchor.heading must be a non-empty string")
        if not isinstance(occurrence, int) or isinstance(occurrence, bool) or occurrence < 1:
            raise EditSchemaError("anchor.occurrence must be an integer >= 1")
        return cls(heading=heading, occurrence=occurrence)


@dataclass(frozen=True)
class ParaAnchor:
    para_id: str
    text_hash: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ParaAnchor:
        if not isinstance(data, dict):
            raise EditSchemaError("paragraph anchor must be an object")
        para_id = data.get("para_id")
        text_hash = data.get("text_hash")
        if not isinstance(para_id, str) or not para_id:
            raise EditSchemaError("anchor.para_id must be a non-empty string")
        if not isinstance(text_hash, str) or len(text_hash) < 6:
            raise EditSchemaError("anchor.text_hash must be at least 6 characters")
        return cls(para_id=para_id, text_hash=text_hash)


@dataclass(frozen=True)
class ContentBlock:
    type: str
    text: str | None = None
    items: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContentBlock:
        if not isinstance(data, dict):
            raise EditSchemaError("content block must be an object")
        btype = data.get("type")
        if btype == "paragraph":
            text = data.get("text")
            if not isinstance(text, str):
                raise EditSchemaError("paragraph block requires string 'text'")
            return cls(type="paragraph", text=text)
        if btype == "bullets":
            items = data.get("items")
            if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
                raise EditSchemaError("bullets block requires list[str] 'items'")
            return cls(type="bullets", items=items)
        raise EditSchemaError(f"unsupported content block type: {btype!r}")


@dataclass(frozen=True)
class EditPlan:
    task_id: str
    target: EditTarget
    ops: list[dict[str, Any]]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EditPlan:
        if not isinstance(data, dict):
            raise EditSchemaError("edit plan must be a JSON object")
        task_id = data.get("task_id")
        if not isinstance(task_id, str) or not TASK_ID_RE.match(task_id):
            raise EditSchemaError("task_id must match ^[a-zA-Z0-9_-]+$")
        target = EditTarget.from_dict(data.get("target"))
        raw_ops = data.get("ops")
        if not isinstance(raw_ops, list) or not raw_ops:
            raise EditSchemaError("ops must be a non-empty array")

        validated_ops: list[dict[str, Any]] = []
        for idx, op_obj in enumerate(raw_ops):
            validated_ops.append(_validate_op(op_obj, idx))
        return cls(task_id=task_id, target=target, ops=validated_ops)


def _validate_op(op_obj: Any, idx: int) -> dict[str, Any]:
    if not isinstance(op_obj, dict):
        raise EditSchemaError(f"ops[{idx}] must be an object")
    op_name = op_obj.get("op")
    if op_name not in SUPPORTED_OPS:
        raise EditSchemaError(f"ops[{idx}] has unsupported op: {op_name!r}")

    if op_name in {"insert_section_after", "append_section"}:
        if op_name == "insert_section_after":
            HeadingAnchor.from_dict(op_obj.get("anchor"))
        heading = op_obj.get("heading")
        level = op_obj.get("level")
        blocks = op_obj.get("blocks")
        if not isinstance(heading, str) or not heading:
            raise EditSchemaError(f"ops[{idx}].heading must be a non-empty string")
        if not isinstance(level, int) or isinstance(level, bool) or not (1 <= level <= 6):
            raise EditSchemaError(f"ops[{idx}].level must be an integer between 1 and 6")
        if not isinstance(blocks, list):
            raise EditSchemaError(f"ops[{idx}].blocks must be a list")
        for b in blocks:
            ContentBlock.from_dict(b)
    elif op_name == "replace_text":
        ParaAnchor.from_dict(op_obj.get("anchor"))
        find = op_obj.get("find")
        replace = op_obj.get("replace")
        if not isinstance(find, str) or not find:
            raise EditSchemaError(f"ops[{idx}].find must be a non-empty string")
        if not isinstance(replace, str):
            raise EditSchemaError(f"ops[{idx}].replace must be a string")
    elif op_name == "replace_paragraph":
        ParaAnchor.from_dict(op_obj.get("anchor"))
        if not isinstance(op_obj.get("text"), str):
            raise EditSchemaError(f"ops[{idx}].text must be a string")
    elif op_name == "add_table":
        if "anchor" in op_obj and op_obj["anchor"] is not None:
            HeadingAnchor.from_dict(op_obj["anchor"])
        headers = op_obj.get("headers")
        rows = op_obj.get("rows")
        if not isinstance(headers, list) or not headers or not all(isinstance(h, str) for h in headers):
            raise EditSchemaError(f"ops[{idx}].headers must be a non-empty list of strings")
        if not isinstance(rows, list) or not all(
            isinstance(r, list) and all(isinstance(c, str) for c in r) for r in rows
        ):
            raise EditSchemaError(f"ops[{idx}].rows must be a list of string lists")
    elif op_name == "apply_style":
        ParaAnchor.from_dict(op_obj.get("anchor"))
        style = op_obj.get("style")
        if not isinstance(style, str) or not style:
            raise EditSchemaError(f"ops[{idx}].style must be a non-empty string")
    elif op_name == "delete_block":
        ParaAnchor.from_dict(op_obj.get("anchor"))

    return dict(op_obj)
