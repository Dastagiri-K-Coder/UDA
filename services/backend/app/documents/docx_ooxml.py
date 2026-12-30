from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

ET.register_namespace("w", W_NS)
ET.register_namespace("r", R_NS)


def _w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def text_hash12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


class DocxEngineError(RuntimeError):
    """Base error for deterministic DOCX OOXML engine."""


class AnchorMismatchError(DocxEngineError):
    """Raised when a target para_id/text_hash or heading anchor does not match."""


class FidelityGateError(DocxEngineError):
    """Raised when a document fails no-op round-trip fidelity checks."""


@dataclass(frozen=True)
class InspectedParagraph:
    para_id: str
    index: int
    text: str
    text_hash: str
    style: str | None
    heading_level: int | None


@dataclass(frozen=True)
class InspectedDocument:
    relative_path: str
    sha256: str
    paragraphs: list[InspectedParagraph]
    table_count: int
    parts: list[str]
    has_tracked_changes: bool
    has_comments: bool


_HEADING_RE = re.compile(r"^Heading(\d)$", re.IGNORECASE)


def _extract_p_text(p_elem: ET.Element) -> str:
    parts: list[str] = []
    for elem in p_elem.iter():
        if elem.tag == _w("t") and elem.text:
            parts.append(elem.text)
        elif elem.tag == _w("tab"):
            parts.append("\t")
        elif elem.tag in (_w("br"), _w("cr")):
            parts.append("\n")
    return "".join(parts)


def _extract_p_style(p_elem: ET.Element) -> str | None:
    ppr = p_elem.find(_w("pPr"))
    if ppr is None:
        return None
    pstyle = ppr.find(_w("pStyle"))
    if pstyle is None:
        return None
    return pstyle.attrib.get(_w("val")) or pstyle.attrib.get("val")


def _heading_level_from_style(style: str | None) -> int | None:
    if not style:
        return None
    m = _HEADING_RE.match(style.strip())
    if m:
        return int(m.group(1))
    return None


def inspect_docx(docx_path: Path, relative_path: str = "") -> InspectedDocument:
    if not docx_path.is_file():
        raise DocxEngineError(f"DOCX file not found: {docx_path}")
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            parts = sorted(zf.namelist())
            if "word/document.xml" not in parts or "[Content_Types].xml" not in parts:
                raise DocxEngineError(f"Invalid DOCX package structure: {docx_path}")
            doc_xml = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise DocxEngineError(f"Corrupted DOCX zip container: {docx_path}") from exc

    try:
        root = ET.fromstring(doc_xml)
    except ET.ParseError as exc:
        raise DocxEngineError(f"Invalid word/document.xml: {exc}") from exc

    body = root.find(_w("body"))
    if body is None:
        raise DocxEngineError("Missing <w:body> in word/document.xml")

    paragraphs: list[InspectedParagraph] = []
    table_count = 0
    has_tracked = False
    p_idx = 0

    for child in body:
        if child.tag == _w("p"):
            p_idx += 1
            text = _extract_p_text(child)
            style = _extract_p_style(child)
            paragraphs.append(
                InspectedParagraph(
                    para_id=f"p_{p_idx:04d}",
                    index=p_idx - 1,
                    text=text,
                    text_hash=text_hash12(text),
                    style=style,
                    heading_level=_heading_level_from_style(style),
                )
            )
            if child.find(f".//{_w('ins')}") is not None or child.find(f".//{_w('del')}") is not None:
                has_tracked = True
        elif child.tag == _w("tbl"):
            table_count += 1

    return InspectedDocument(
        relative_path=relative_path or docx_path.name,
        sha256=file_sha256(docx_path),
        paragraphs=paragraphs,
        table_count=table_count,
        parts=parts,
        has_tracked_changes=has_tracked,
        has_comments="word/comments.xml" in parts,
    )


def _make_paragraph_element(text: str, style: str | None = None) -> ET.Element:
    p = ET.Element(_w("p"))
    if style:
        ppr = ET.SubElement(p, _w("pPr"))
        pstyle = ET.SubElement(ppr, _w("pStyle"))
        pstyle.set(_w("val"), style)
    r = ET.SubElement(p, _w("r"))
    t = ET.SubElement(r, _w("t"))
    if text.startswith(" ") or text.endswith(" "):
        t.set(f"{{{XML_NS}}}space", "preserve")
    t.text = text
    return p


def _make_table_element(headers: list[str], rows: list[list[str]]) -> ET.Element:
    tbl = ET.Element(_w("tbl"))
    tbl_pr = ET.SubElement(tbl, _w("tblPr"))
    tbl_w = ET.SubElement(tbl_pr, _w("tblW"))
    tbl_w.set(_w("w"), "0")
    tbl_w.set(_w("type"), "auto")

    all_rows = [headers] + list(rows)
    for row_vals in all_rows:
        tr = ET.SubElement(tbl, _w("tr"))
        for col_idx in range(len(headers)):
            val = row_vals[col_idx] if col_idx < len(row_vals) else ""
            tc = ET.SubElement(tr, _w("tc"))
            tc.append(_make_paragraph_element(val))
    return tbl


def _find_body_insert_index_before_sectpr(body: ET.Element) -> int:
    children = list(body)
    for i, el in enumerate(children):
        if el.tag == _w("sectPr"):
            return i
    return len(children)


def _find_heading_section_end(body: ET.Element, heading: str, occurrence: int) -> int:
    children = list(body)
    matches = 0
    start_idx = -1
    target_level = 6

    for i, el in enumerate(children):
        if el.tag != _w("p"):
            continue
        txt = _extract_p_text(el).strip()
        lvl = _heading_level_from_style(_extract_p_style(el))
        if txt == heading.strip():
            matches += 1
            if matches == occurrence:
                start_idx = i
                target_level = lvl or 6
                break

    if start_idx == -1:
        raise AnchorMismatchError(
            f"Heading anchor not found: {heading!r} (occurrence {occurrence})"
        )

    # Advance past paragraphs/tables belonging to this heading until next heading <= target_level or sectPr.
    j = start_idx + 1
    while j < len(children):
        el = children[j]
        if el.tag == _w("sectPr"):
            break
        if el.tag == _w("p"):
            lvl = _heading_level_from_style(_extract_p_style(el))
            if lvl is not None and lvl <= target_level:
                break
        j += 1
    return j


def _resolve_para_element(
    body: ET.Element, para_id: str, expected_text_hash: str
) -> tuple[int, ET.Element]:
    p_counter = 0
    for body_idx, el in enumerate(list(body)):
        if el.tag == _w("p"):
            p_counter += 1
            cur_id = f"p_{p_counter:04d}"
            if cur_id == para_id:
                actual_hash = text_hash12(_extract_p_text(el))
                if actual_hash != expected_text_hash:
                    raise AnchorMismatchError(
                        f"Text hash mismatch for {para_id}: expected {expected_text_hash}, got {actual_hash}"
                    )
                return body_idx, el
    raise AnchorMismatchError(f"Paragraph anchor not found: {para_id}")


def _set_paragraph_text(p_elem: ET.Element, new_text: str) -> None:
    ppr = p_elem.find(_w("pPr"))
    # Capture first run's rPr if present so font/formatting stays consistent.
    first_r = p_elem.find(_w("r"))
    first_rpr = first_r.find(_w("rPr")) if first_r is not None else None

    for child in list(p_elem):
        if child is not ppr:
            p_elem.remove(child)

    r = ET.SubElement(p_elem, _w("r"))
    if first_rpr is not None:
        r.append(first_rpr)
    t = ET.SubElement(r, _w("t"))
    if new_text.startswith(" ") or new_text.endswith(" "):
        t.set(f"{{{XML_NS}}}space", "preserve")
    t.text = new_text


def _set_paragraph_style(p_elem: ET.Element, style: str) -> None:
    ppr = p_elem.find(_w("pPr"))
    if ppr is None:
        ppr = ET.Element(_w("pPr"))
        p_elem.insert(0, ppr)
    pstyle = ppr.find(_w("pStyle"))
    if pstyle is None:
        pstyle = ET.SubElement(ppr, _w("pStyle"))
    pstyle.set(_w("val"), style)


def _build_section_elements(heading: str, level: int, blocks: list[dict[str, Any]]) -> list[ET.Element]:
    elements: list[ET.Element] = [_make_paragraph_element(heading, style=f"Heading{level}")]
    for blk in blocks:
        if blk["type"] == "paragraph":
            elements.append(_make_paragraph_element(blk["text"], style="Normal"))
        elif blk["type"] == "bullets":
            for item in blk["items"]:
                elements.append(_make_paragraph_element(item, style="ListBullet"))
    return elements


def apply_ops_to_staging(
    source_docx: Path,
    staging_docx: Path,
    ops: list[dict[str, Any]],
) -> dict[str, Any]:
    """Apply validated edit operations to `source_docx` and write result to `staging_docx`."""
    staging_docx.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(source_docx, "r") as src_zf:
        all_parts = {name: src_zf.read(name) for name in src_zf.namelist()}

    if "word/document.xml" not in all_parts:
        raise DocxEngineError("Missing word/document.xml in source DOCX")

    root = ET.fromstring(all_parts["word/document.xml"])
    body = root.find(_w("body"))
    if body is None:
        raise DocxEngineError("Missing <w:body> in word/document.xml")

    # Map original paragraph anchors before insertions shift indices.
    original_para_map: dict[str, tuple[ET.Element, str]] = {}
    p_counter = 0
    for el in list(body):
        if el.tag == _w("p"):
            p_counter += 1
            pid = f"p_{p_counter:04d}"
            original_para_map[pid] = (el, text_hash12(_extract_p_text(el)))

    modified_para_ids: set[str] = set()
    deleted_para_ids: set[str] = set()
    added_elements = 0

    for op_obj in ops:
        op = op_obj["op"]
        if op == "append_section":
            insert_at = _find_body_insert_index_before_sectpr(body)
            new_els = _build_section_elements(
                op_obj["heading"], op_obj["level"], op_obj["blocks"]
            )
            for offset, el in enumerate(new_els):
                body.insert(insert_at + offset, el)
            added_elements += len(new_els)

        elif op == "insert_section_after":
            anchor = op_obj["anchor"]
            insert_at = _find_heading_section_end(
                body, anchor["heading"], anchor.get("occurrence", 1)
            )
            new_els = _build_section_elements(
                op_obj["heading"], op_obj["level"], op_obj["blocks"]
            )
            for offset, el in enumerate(new_els):
                body.insert(insert_at + offset, el)
            added_elements += len(new_els)

        elif op == "replace_text":
            anchor = op_obj["anchor"]
            pid = anchor["para_id"]
            if pid not in original_para_map:
                raise AnchorMismatchError(f"Paragraph anchor not found: {pid}")
            p_el, orig_hash = original_para_map[pid]
            if orig_hash != anchor["text_hash"]:
                raise AnchorMismatchError(
                    f"Text hash mismatch for {pid}: expected {anchor['text_hash']}, got {orig_hash}"
                )
            cur_text = _extract_p_text(p_el)
            if op_obj["find"] not in cur_text:
                raise AnchorMismatchError(
                    f"Substring {op_obj['find']!r} not found in {pid}"
                )
            _set_paragraph_text(p_el, cur_text.replace(op_obj["find"], op_obj["replace"]))
            modified_para_ids.add(pid)

        elif op == "replace_paragraph":
            anchor = op_obj["anchor"]
            pid = anchor["para_id"]
            if pid not in original_para_map:
                raise AnchorMismatchError(f"Paragraph anchor not found: {pid}")
            p_el, orig_hash = original_para_map[pid]
            if orig_hash != anchor["text_hash"]:
                raise AnchorMismatchError(
                    f"Text hash mismatch for {pid}: expected {anchor['text_hash']}, got {orig_hash}"
                )
            _set_paragraph_text(p_el, op_obj["text"])
            modified_para_ids.add(pid)

        elif op == "apply_style":
            anchor = op_obj["anchor"]
            pid = anchor["para_id"]
            if pid not in original_para_map:
                raise AnchorMismatchError(f"Paragraph anchor not found: {pid}")
            p_el, orig_hash = original_para_map[pid]
            if orig_hash != anchor["text_hash"]:
                raise AnchorMismatchError(
                    f"Text hash mismatch for {pid}: expected {anchor['text_hash']}, got {orig_hash}"
                )
            _set_paragraph_style(p_el, op_obj["style"])
            modified_para_ids.add(pid)

        elif op == "delete_block":
            anchor = op_obj["anchor"]
            pid = anchor["para_id"]
            if pid not in original_para_map:
                raise AnchorMismatchError(f"Paragraph anchor not found: {pid}")
            p_el, orig_hash = original_para_map[pid]
            if orig_hash != anchor["text_hash"]:
                raise AnchorMismatchError(
                    f"Text hash mismatch for {pid}: expected {anchor['text_hash']}, got {orig_hash}"
                )
            body.remove(p_el)
            deleted_para_ids.add(pid)

        elif op == "add_table":
            if "anchor" in op_obj and op_obj["anchor"] is not None:
                insert_at = _find_heading_section_end(
                    body,
                    op_obj["anchor"]["heading"],
                    op_obj["anchor"].get("occurrence", 1),
                )
            else:
                insert_at = _find_body_insert_index_before_sectpr(body)
            tbl = _make_table_element(op_obj["headers"], op_obj["rows"])
            body.insert(insert_at, tbl)
            added_elements += 1

        else:
            raise DocxEngineError(f"Unsupported operation: {op}")

    updated_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    all_parts["word/document.xml"] = updated_xml

    with zipfile.ZipFile(staging_docx, "w", compression=zipfile.ZIP_DEFLATED) as out_zf:
        for name, data in all_parts.items():
            out_zf.writestr(name, data)

    return {
        "modified_para_ids": sorted(modified_para_ids),
        "deleted_para_ids": sorted(deleted_para_ids),
        "added_elements": added_elements,
        "original_paragraph_count": p_counter,
    }


def check_noop_roundtrip_fidelity(source_docx: Path, tmp_docx: Path) -> None:
    """S-13 No-op round-trip fidelity gate: load, save with zero ops, compare XML parts & structure."""
    apply_ops_to_staging(source_docx, tmp_docx, [])
    with zipfile.ZipFile(source_docx, "r") as a, zipfile.ZipFile(tmp_docx, "r") as b:
        a_names = sorted(a.namelist())
        b_names = sorted(b.namelist())
        if a_names != b_names:
            raise FidelityGateError(f"ZIP parts changed on no-op round-trip: {a_names} != {b_names}")
        for name in a_names:
            if name == "word/document.xml":
                # Compare canonicalized XML tree structure/text
                a_c14n = ET.canonicalize(a.read(name).decode("utf-8"))
                b_c14n = ET.canonicalize(b.read(name).decode("utf-8"))
                if a_c14n != b_c14n:
                    raise FidelityGateError("word/document.xml canonical XML diverged on no-op round-trip")
            elif a.read(name) != b.read(name):
                raise FidelityGateError(f"Non-document part modified on no-op round-trip: {name}")


def create_minimal_docx(output_path: Path, title: str, sections: list[tuple[str, list[str]]]) -> Path:
    """Create a valid, LibreOffice-compatible OOXML DOCX file for testing and fixtures."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        "</Relationships>"
    )
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{W_NS}">'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/></w:style>'
        "</w:styles>"
    )

    doc = ET.Element(_w("document"))
    body = ET.SubElement(doc, _w("body"))
    body.append(_make_paragraph_element(title, style="Heading1"))
    for heading, paras in sections:
        body.append(_make_paragraph_element(heading, style="Heading2"))
        for p_txt in paras:
            body.append(_make_paragraph_element(p_txt, style="Normal"))
    ET.SubElement(body, _w("sectPr"))
    doc_xml = ET.tostring(doc, encoding="utf-8", xml_declaration=True)

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("word/styles.xml", styles)
        zf.writestr("word/document.xml", doc_xml)

    return output_path
