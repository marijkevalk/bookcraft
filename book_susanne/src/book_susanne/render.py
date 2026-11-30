"""Rendering with LibreOffice (PRD I1): page count, page numbers for the table
of contents, page previews. Runs headless on the server; LibreOffice lays out
pages slightly differently from Word, so page numbers are a close estimate for
the DOCX files (and exact for the print PDFs it makes itself)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from book_susanne.structure import norm

PROFILE = Path(os.environ.get("BOOK_SUSANNE_LO_PROFILE", "/srv/bookcraft/state/lo-profile"))


class RenderError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("soffice") is not None


# Print export (F11): images kept as they are (no JPEG recompression, no
# downsampling), every font embedded, PDF bookmarks for the headings.
PRINT_OPTIONS = (
    '{"UseLosslessCompression":{"type":"boolean","value":"true"},'
    '"ReduceImageResolution":{"type":"boolean","value":"false"},'
    '"EmbedStandardFonts":{"type":"boolean","value":"true"},'
    '"ExportBookmarks":{"type":"boolean","value":"true"}}'
)
# LibreOffice snaps a page size on import to a nearby paper format it knows:
# 6 x 9 in (12960 twips high) comes out 0.16 pt taller. A copy nudged by a few
# twips comes out exact; the PDF's page size is always measured (11.1).
NUDGES = (0, -2, -4, 2, 4, -6, 6)
_nudge_cache: dict[tuple[int, int], int] = {}
NUDGE_FILE = PROFILE.parent / "page-nudges.json"  # remembered between runs


def _remembered(size: tuple[int, int]) -> int | None:
    if size in _nudge_cache:
        return _nudge_cache[size]
    try:
        data = json.loads(NUDGE_FILE.read_text())
        return int(data[f"{size[0]}x{size[1]}"])
    except (OSError, ValueError, KeyError):
        return None


def _remember(size: tuple[int, int], delta: int) -> None:
    _nudge_cache[size] = delta
    try:
        data = json.loads(NUDGE_FILE.read_text()) if NUDGE_FILE.exists() else {}
        data[f"{size[0]}x{size[1]}"] = delta
        NUDGE_FILE.write_text(json.dumps(data))
    except (OSError, ValueError):
        pass


def _convert(docx: Path, outdir: Path, timeout: int, options: str) -> Path:
    profile = PROFILE if PROFILE.parent.exists() else Path(tempfile.gettempdir()) / "bs-lo-profile"
    profile.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--norestore",
            "--convert-to",
            f"pdf:writer_pdf_Export{':' + options if options else ''}",
            "--outdir",
            str(outdir),
            str(docx),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    pdf = outdir / (docx.stem + ".pdf")
    if res.returncode != 0 or not pdf.exists():
        raise RenderError(f"LibreOffice failed: {res.stderr.strip()[-300:] or res.stdout[-300:]}")
    return pdf


def page_size_twips(docx: Path) -> tuple[int, int] | None:
    """The (width, height) of the document's pages, if every section agrees."""
    with zipfile.ZipFile(docx) as z:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    sizes = {
        (int(w), int(h)) for w, h in re.findall(r'<w:pgSz[^>]*?w:w="(\d+)"[^>]*?w:h="(\d+)"', xml)
    }
    return sizes.pop() if len(sizes) == 1 else None


def _nudged(docx: Path, delta: int, workdir: Path) -> Path:
    copy = workdir / f"{docx.stem}.docx"
    with zipfile.ZipFile(docx) as src, zipfile.ZipFile(copy, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "word/document.xml":
                text = data.decode("utf-8")
                text = re.sub(
                    r'(<w:pgSz[^>]*?w:h=")(\d+)(")',
                    lambda m: f"{m.group(1)}{int(m.group(2)) + delta}{m.group(3)}",
                    text,
                )
                data = text.encode("utf-8")
            dst.writestr(item, data)
    return copy


def pdf_page_sizes(pdf: Path) -> set[tuple[float, float]]:
    from pypdf import PdfReader

    return {
        (round(float(p.mediabox.width), 2), round(float(p.mediabox.height), 2))
        for p in PdfReader(str(pdf)).pages
    }


def to_pdf(docx: Path, outdir: Path, timeout: int = 600, options: str = "") -> Path:
    """Convert a DOCX to PDF with headless LibreOffice, at the document's exact
    page size (see NUDGES)."""
    if not available():
        raise RenderError("LibreOffice (soffice) is not installed")
    outdir.mkdir(parents=True, exist_ok=True)
    size = page_size_twips(docx)
    if size is None:
        return _convert(docx, outdir, timeout, options)
    want = (round(size[0] / 20, 2), round(size[1] / 20, 2))
    known = _remembered(size)
    tried = [known] if known is not None else []
    tried += [n for n in NUDGES if n not in tried]
    pdf = None
    for delta in tried:
        if delta == 0:
            pdf = _convert(docx, outdir, timeout, options)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                pdf = _convert(_nudged(docx, delta, Path(tmp)), outdir, timeout, options)
        if pdf_page_sizes(pdf) == {want}:
            if delta != known:
                _remember(size, delta)
            return pdf
    assert pdf is not None
    return pdf  # not exact: the page-size check (11.1) reports it


def page_texts(pdf: Path) -> list[str]:
    from pypdf import PdfReader

    return [page.extract_text() or "" for page in PdfReader(str(pdf)).pages]


def hyphenated_words(pdf: Path) -> list[tuple[int, str]]:
    """Every word broken at a line end in the rendering, as (page, word) with
    the break shown as a hyphen — for the report (2026-11-30, Marijke)."""
    out = []
    for n, text in enumerate(page_texts(pdf), start=1):
        for m in re.finditer(r"([^\W\d_]+)-\n([^\W\d_]+)", text):
            out.append((n, f"{m.group(1)}-{m.group(2)}"))
    return out


def _squash(text: str) -> str:
    """For finding a heading on a page: no hyphenation breaks, no whitespace."""
    return "".join(norm(text.replace("-\n", "").replace("­", "")).split()).lower()


def find_pages(
    pages: list[str], items: list[tuple[str, str]], start_page: int = 1
) -> dict[str, int]:
    """Page number (1-based) of each (text, key), searching in order from the
    previous find, so a title that also appears in the table of contents is
    found where it really is."""
    squashed = [_squash(p) for p in pages]
    found: dict[str, int] = {}
    page = max(0, start_page - 1)
    for text, key in items:
        needle = _squash(text)[:40]
        if not needle:
            continue
        for n in range(page, len(squashed)):
            if needle in squashed[n]:
                found[key] = n + 1
                page = n
                break
    return found


def fonts_in(pdf: Path) -> set[str]:
    """Names of the fonts embedded in a PDF (12.6: no font substituted)."""
    from pypdf import PdfReader

    names: set[str] = set()
    for page in PdfReader(str(pdf)).pages:
        res = page.get("/Resources") or {}
        fonts = res.get("/Font") or {}
        for ref in fonts.values():
            f = ref.get_object()
            base = str(f.get("/BaseFont", ""))
            names.add(base.split("+", 1)[-1].lstrip("/"))
    return names


def heading_pages(pdf: Path) -> list[tuple[str, int]]:
    """(title, page) for every heading LibreOffice exported as a PDF bookmark,
    in document order — exact page numbers, no text search needed."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf))
    out: list[tuple[str, int]] = []

    def walk(items: list[object]) -> None:
        for it in items:
            if isinstance(it, list):
                walk(it)
            else:
                title = str(getattr(it, "title", ""))
                n = reader.get_destination_page_number(it)  # type: ignore[arg-type]
                out.append((title, (n or 0) + 1))

    walk(list(reader.outline))
    return out


def page_count(pdf: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(pdf)).pages)
