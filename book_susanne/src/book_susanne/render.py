"""Rendering with LibreOffice (PRD I1): page count, page numbers for the table
of contents, page previews. Runs headless on the server; LibreOffice lays out
pages slightly differently from Word, so page numbers are a close estimate for
the DOCX files (and exact for the print PDFs it makes itself)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from book_susanne.structure import norm

PROFILE = Path(os.environ.get("BOOK_SUSANNE_LO_PROFILE", "/srv/bookcraft/state/lo-profile"))


class RenderError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("soffice") is not None


def to_pdf(docx: Path, outdir: Path, timeout: int = 600) -> Path:
    """Convert a DOCX to PDF with headless LibreOffice."""
    if not available():
        raise RenderError("LibreOffice (soffice) is not installed")
    outdir.mkdir(parents=True, exist_ok=True)
    profile = PROFILE if PROFILE.parent.exists() else Path(tempfile.gettempdir()) / "bs-lo-profile"
    profile.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            "soffice",
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf:writer_pdf_Export",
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


def page_texts(pdf: Path) -> list[str]:
    from pypdf import PdfReader

    return [page.extract_text() or "" for page in PdfReader(str(pdf)).pages]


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
