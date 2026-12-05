"""Format, then render twice: the second pass fills the page numbers into the
table of contents and the lists (PRD F6, check 4.4)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from book_susanne import render
from book_susanne.formatter import FormatResult, format_book
from book_susanne.structure import Structure, norm


@dataclass
class Built:
    result: FormatResult
    docx: Path
    pdf: Path | None
    pages: int | None
    note: str = ""
    toc_pages: dict[str, int] | None = None  # bookmark → page, as pre-filled


def page_map(pdf: Path, res: FormatResult) -> dict[str, int]:
    """Bookmark → page: headings from the PDF's bookmarks, captions by search."""
    outline = render.heading_pages(pdf)
    found: dict[str, int] = {}
    j = 0
    for _level, text, mark in res.toc_entries:
        while j < len(outline) and norm(outline[j][0]) != norm(text):
            j += 1
        if j < len(outline):
            found[mark] = outline[j][1]
            j += 1
    start = outline[0][1] if outline else 1
    texts = render.page_texts(pdf)
    # captions are searched only before the lists at the back — the lists repeat them
    titles = [render._squash(x) for x in res.list_titles]
    end = next(
        (
            n + 1
            for n, p in enumerate(texts)
            if titles and render._squash(p).startswith(tuple(titles))
        ),
        len(texts) + 1,
    )
    items = [(t, m) for t, m in res.figure_entries + res.table_entries]
    found.update(render.find_pages(texts[: end - 1], items, start))
    return found


def build(
    original: Path,
    out_docx: Path,
    st: Structure,
    layout: dict[str, Any],
    mode: str,
    workdir: Path,
    *,
    body: tuple[float, float] | None = None,
    removed_links: set[str] | None = None,
    render_pdf: bool = True,
    swaps: dict[str, Path] | None = None,
    toc_numbers: bool = True,
) -> Built:
    res = format_book(
        original,
        out_docx,
        st,
        layout,
        mode,
        body=body,
        removed_links=removed_links,
        swaps=swaps,
        toc_numbers=toc_numbers,
    )
    if not render_pdf or not render.available():
        return Built(res, out_docx, None, None, "not rendered (LibreOffice not available)")
    workdir.mkdir(parents=True, exist_ok=True)
    pdf = render.to_pdf(out_docx, workdir)
    pages = page_map(pdf, res)
    res = format_book(
        original,
        out_docx,
        st,
        layout,
        mode,
        body=body,
        removed_links=removed_links,
        pages=pages,
        swaps=swaps,
        toc_numbers=toc_numbers,
    )
    pdf = render.to_pdf(out_docx, workdir)
    return Built(res, out_docx, pdf, render.page_count(pdf), toc_pages=pages)
