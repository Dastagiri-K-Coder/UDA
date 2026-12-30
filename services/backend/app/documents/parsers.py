from __future__ import annotations

import csv
from dataclasses import dataclass
from html.parser import HTMLParser
import io
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

from app.documents.docx_ooxml import DocxEngineError, file_sha256, inspect_docx, text_hash12


class DocumentParseError(RuntimeError):
    """Raised when a document cannot be parsed (corrupted, encrypted, unsupported)."""


@dataclass(frozen=True)
class UnifiedChunk:
    section: str | None
    page_number: int | None
    para_id: str | None
    text_hash: str
    content: str
    extraction_method: str
    confidence: float = 1.0

    def to_dict(self) -> dict:
        return {
            "section": self.section,
            "page_number": self.page_number,
            "para_id": self.para_id,
            "text_hash": self.text_hash,
            "content": self.content,
            "extraction_method": self.extraction_method,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class UnifiedDocument:
    relative_path: str
    extension: str
    sha256: str
    parser_name: str
    parser_version: str
    chunks: list[UnifiedChunk]


SUPPORTED_READ_EXTENSIONS = frozenset(
    {".docx", ".pdf", ".txt", ".md", ".csv", ".html", ".htm", ".xlsx", ".pptx"}
)


def parse_document(path: Path, relative_path: str | None = None, *, tier: int = 1) -> UnifiedDocument:
    """Tiered document parser (S-20). Tier 1 uses lightweight deterministic parsers."""
    if tier != 1:
        raise DocumentParseError(f"Optional parser tier {tier} is not installed in this environment")
    if not path.is_file():
        raise DocumentParseError(f"File does not exist: {path}")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_READ_EXTENSIONS:
        raise DocumentParseError(f"Unsupported extension: {ext}")

    rel = relative_path or path.name
    sha = file_sha256(path)

    if ext == ".docx":
        return _parse_docx(path, rel, sha)
    if ext == ".pdf":
        return _parse_pdf(path, rel, sha)
    if ext in (".txt", ".md"):
        return _parse_text_or_markdown(path, rel, sha, ext)
    if ext == ".csv":
        return _parse_csv(path, rel, sha)
    if ext in (".html", ".htm"):
        return _parse_html(path, rel, sha)
    if ext == ".xlsx":
        return _parse_xlsx(path, rel, sha)
    if ext == ".pptx":
        return _parse_pptx(path, rel, sha)
    raise DocumentParseError(f"Unsupported extension: {ext}")


def _parse_docx(path: Path, rel: str, sha: str) -> UnifiedDocument:
    header = path.read_bytes()[:8]
    if header.startswith(b"\xd0\xcf\x11\xe0"):
        raise DocumentParseError(f"Encrypted or legacy binary DOC container is not supported: {rel}")
    try:
        inspected = inspect_docx(path, relative_path=rel)
    except DocxEngineError as exc:
        raise DocumentParseError(str(exc)) from exc

    chunks: list[UnifiedChunk] = []
    current_section: str | None = None
    for p in inspected.paragraphs:
        if p.heading_level is not None and p.text.strip():
            current_section = p.text.strip()
        if not p.text.strip():
            continue
        chunks.append(
            UnifiedChunk(
                section=current_section,
                page_number=None,
                para_id=p.para_id,
                text_hash=p.text_hash,
                content=p.text,
                extraction_method="tier1_docx_ooxml",
            )
        )
    return UnifiedDocument(
        relative_path=rel,
        extension=".docx",
        sha256=sha,
        parser_name="tier1_docx_ooxml",
        parser_version="0.1.0",
        chunks=chunks,
    )


def _parse_pdf(path: Path, rel: str, sha: str) -> UnifiedDocument:
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted:
            raise DocumentParseError(f"Encrypted PDF cannot be indexed: {rel}")
        chunks: list[UnifiedChunk] = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                chunks.append(
                    UnifiedChunk(
                        section=f"Page {idx}",
                        page_number=idx,
                        para_id=None,
                        text_hash=text_hash12(txt),
                        content=txt,
                        extraction_method="tier1_pypdf",
                    )
                )
        return UnifiedDocument(
            relative_path=rel,
            extension=".pdf",
            sha256=sha,
            parser_name="tier1_pypdf",
            parser_version="0.1.0",
            chunks=chunks,
        )
    except ImportError:
        return _parse_pdf_stdlib(path, rel, sha)


_PDF_STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.DOTALL)
_PDF_TJ_RE = re.compile(rb"\((?:\\.|[^\\)])*\)\s*Tj")


def _parse_pdf_stdlib(path: Path, rel: str, sha: str) -> UnifiedDocument:
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        raise DocumentParseError(f"Invalid PDF header: {rel}")
    if b"/Encrypt" in raw:
        raise DocumentParseError(f"Encrypted PDF cannot be indexed: {rel}")

    chunks: list[UnifiedChunk] = []
    for page_idx, m in enumerate(_PDF_STREAM_RE.finditer(raw), start=1):
        stream_data = m.group(1)
        try:
            decoded = zlib.decompress(stream_data)
        except zlib.error:
            decoded = stream_data

        parts: list[str] = []
        for tj in _PDF_TJ_RE.findall(decoded):
            inner = tj.rsplit(b")", 1)[0][1:]
            inner = inner.replace(rb"\(", b"(").replace(rb"\)", b")").replace(rb"\\", b"\\")
            parts.append(inner.decode("latin-1", errors="replace"))
        text = " ".join(p.strip() for p in parts if p.strip()).strip()
        if text:
            chunks.append(
                UnifiedChunk(
                    section=f"Page {page_idx}",
                    page_number=page_idx,
                    para_id=None,
                    text_hash=text_hash12(text),
                    content=text,
                    extraction_method="tier1_pdf_stdlib",
                )
            )
    return UnifiedDocument(
        relative_path=rel,
        extension=".pdf",
        sha256=sha,
        parser_name="tier1_pdf_stdlib",
        parser_version="0.1.0",
        chunks=chunks,
    )


def _parse_text_or_markdown(path: Path, rel: str, sha: str, ext: str) -> UnifiedDocument:
    text = path.read_text(encoding="utf-8", errors="replace")
    chunks: list[UnifiedChunk] = []
    current_section: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if not buf:
            return
        block = "\n".join(buf).strip()
        buf.clear()
        if block:
            chunks.append(
                UnifiedChunk(
                    section=current_section,
                    page_number=None,
                    para_id=None,
                    text_hash=text_hash12(block),
                    content=block,
                    extraction_method="tier1_text",
                )
            )

    for line in text.splitlines():
        stripped = line.strip()
        if ext == ".md" and stripped.startswith("#"):
            flush()
            current_section = stripped.lstrip("#").strip()
            buf.append(current_section)
            flush()
        elif not stripped:
            flush()
        else:
            buf.append(line)
    flush()

    return UnifiedDocument(
        relative_path=rel,
        extension=ext,
        sha256=sha,
        parser_name="tier1_text",
        parser_version="0.1.0",
        chunks=chunks,
    )


def _parse_csv(path: Path, rel: str, sha: str) -> UnifiedDocument:
    raw = path.read_text(encoding="utf-8", errors="replace")
    reader = csv.reader(io.StringIO(raw))
    rows = list(reader)
    chunks: list[UnifiedChunk] = []
    header = rows[0] if rows else []
    for idx, row in enumerate(rows, start=1):
        line = ", ".join(row).strip()
        if not line:
            continue
        chunks.append(
            UnifiedChunk(
                section=", ".join(header) if header else None,
                page_number=None,
                para_id=f"row_{idx}",
                text_hash=text_hash12(line),
                content=line,
                extraction_method="tier1_csv",
            )
        )
    return UnifiedDocument(
        relative_path=rel,
        extension=".csv",
        sha256=sha,
        parser_name="tier1_csv",
        parser_version="0.1.0",
        chunks=chunks,
    )


class _SimpleHTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._in_skip = False
        self._in_heading = False
        self.current_heading: str | None = None
        self.blocks: list[tuple[str | None, str]] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._in_skip = True
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._flush()
            self._in_heading = True
        elif t in ("p", "li", "div", "tr"):
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._in_skip = False
        elif t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            txt = "".join(self._buf).strip()
            self._buf.clear()
            self._in_heading = False
            if txt:
                self.current_heading = txt
                self.blocks.append((txt, txt))
        elif t in ("p", "li", "div", "tr"):
            self._flush()

    def handle_data(self, data: str) -> None:
        if not self._in_skip:
            self._buf.append(data)

    def _flush(self) -> None:
        txt = " ".join("".join(self._buf).split())
        self._buf.clear()
        if txt:
            self.blocks.append((self.current_heading, txt))


def _parse_html(path: Path, rel: str, sha: str) -> UnifiedDocument:
    parser = _SimpleHTMLTextParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    parser._flush()
    chunks = [
        UnifiedChunk(
            section=sec,
            page_number=None,
            para_id=None,
            text_hash=text_hash12(txt),
            content=txt,
            extraction_method="tier1_html",
        )
        for sec, txt in parser.blocks
    ]
    return UnifiedDocument(
        relative_path=rel,
        extension=path.suffix.lower(),
        sha256=sha,
        parser_name="tier1_html",
        parser_version="0.1.0",
        chunks=chunks,
    )


def _parse_xlsx(path: Path, rel: str, sha: str) -> UnifiedDocument:
    chunks: list[UnifiedChunk] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            shared: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in ss_root.iter():
                    if si.tag.endswith("}t") and si.text:
                        shared.append(si.text)

            sheet_names = sorted(
                n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
            )
            for s_idx, s_name in enumerate(sheet_names, start=1):
                root = ET.fromstring(zf.read(s_name))
                for row_el in root.iter():
                    if not row_el.tag.endswith("}row"):
                        continue
                    row_num = row_el.attrib.get("r", "?")
                    vals: list[str] = []
                    for c_el in row_el:
                        if not c_el.tag.endswith("}c"):
                            continue
                        ctype = c_el.attrib.get("t", "")
                        txt = ""
                        for child in c_el.iter():
                            if child.tag.endswith("}t") and child.text:
                                txt += child.text
                            elif child.tag.endswith("}v") and child.text:
                                if ctype == "s":
                                    idx = int(child.text)
                                    txt = shared[idx] if 0 <= idx < len(shared) else child.text
                                else:
                                    txt = child.text
                        if txt:
                            vals.append(txt)
                    line = " | ".join(vals).strip()
                    if line:
                        chunks.append(
                            UnifiedChunk(
                                section=f"Sheet {s_idx}",
                                page_number=s_idx,
                                para_id=f"row_{row_num}",
                                text_hash=text_hash12(line),
                                content=line,
                                extraction_method="tier1_xlsx_ooxml",
                            )
                        )
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise DocumentParseError(f"Invalid XLSX package {rel}: {exc}") from exc

    return UnifiedDocument(
        relative_path=rel,
        extension=".xlsx",
        sha256=sha,
        parser_name="tier1_xlsx_ooxml",
        parser_version="0.1.0",
        chunks=chunks,
    )


def _parse_pptx(path: Path, rel: str, sha: str) -> UnifiedDocument:
    chunks: list[UnifiedChunk] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            slide_files = sorted(
                n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")
            )
            for idx, s_file in enumerate(slide_files, start=1):
                root = ET.fromstring(zf.read(s_file))
                texts = [el.text.strip() for el in root.iter() if el.tag.endswith("}t") and el.text and el.text.strip()]
                content = "\n".join(texts).strip()
                if content:
                    chunks.append(
                        UnifiedChunk(
                            section=f"Slide {idx}",
                            page_number=idx,
                            para_id=f"slide_{idx}",
                            text_hash=text_hash12(content),
                            content=content,
                            extraction_method="tier1_pptx_ooxml",
                        )
                    )
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        raise DocumentParseError(f"Invalid PPTX package {rel}: {exc}") from exc

    return UnifiedDocument(
        relative_path=rel,
        extension=".pptx",
        sha256=sha,
        parser_name="tier1_pptx_ooxml",
        parser_version="0.1.0",
        chunks=chunks,
    )
