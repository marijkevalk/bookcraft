"""Sample pages (PRD F5): one representative stretch of the book — a chapter
opening, body text, an image with its caption and a table — in each body-text
variant side by side (Q14). Excerpts of the formatted book, so they show the
real layout; the full checks run on the structure preview."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from book_susanne import render
from book_susanne.formatter import format_book
from book_susanne.structure import Structure, norm

MAX_BLOCKS = 70


@dataclass
class Sample:
    label: str
    body: tuple[float, float]
    docx: Path
    pdf: Path | None


def _choose_chapter(doc: Any) -> str | None:
    """The first chapter with an image, a caption and a table; else the first with an image."""
    body = list(doc.element.body.iterchildren())
    chapters: list[tuple[str, int]] = []
    for n, el in enumerate(body):
        if el.tag == qn("w:p"):
            ps = el.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
            if ps is not None and ps.get(qn("w:val")) in ("Heading1", "berschrift1"):
                chapters.append(("".join(t.text or "" for t in el.iter(qn("w:t"))), n))
    best = None
    for k, (title, start) in enumerate(chapters):
        end = chapters[k + 1][1] if k + 1 < len(chapters) else len(body)
        part = body[start:end]
        has_img = any(e.find(f".//{qn('w:drawing')}") is not None for e in part)
        has_tbl = any(e.tag == qn("w:tbl") for e in part)
        if has_img and has_tbl:
            return title
        if has_img and best is None:
            best = title
    return best


def _crop(src: Path, dst: Path, chapter_title: str) -> None:
    doc = Document(str(src))
    body = doc.element.body
    kids = list(body.iterchildren())
    start = next(
        n
        for n, el in enumerate(kids)
        if el.tag == qn("w:p")
        and norm("".join(t.text or "" for t in el.iter(qn("w:t")))) == norm(chapter_title)
        and el.find(f"{qn('w:pPr')}/{qn('w:pStyle')}") is not None
    )
    if start > 0 and kids[start - 1].tag == qn("w:p"):
        start -= 1  # keep the spacer that starts the chapter a quarter page down
    seen_img = seen_tbl = False
    end = min(len(kids) - 1, start + MAX_BLOCKS)
    for n in range(start, min(len(kids) - 1, start + MAX_BLOCKS)):
        el = kids[n]
        seen_img = seen_img or el.find(f".//{qn('w:drawing')}") is not None
        seen_tbl = seen_tbl or el.tag == qn("w:tbl")
        if seen_img and seen_tbl:
            end = min(len(kids) - 1, n + 3)
            break
    for n, el in enumerate(kids):
        if el.tag == qn("w:sectPr"):
            continue
        if not start <= n <= end:
            body.remove(el)
    for el in body.iter(qn("w:p")):
        ppr = el.find(qn("w:pPr"))
        if ppr is not None:
            for sp in ppr.findall(qn("w:sectPr")):
                ppr.remove(sp)
    first = next(body.iterchildren())
    ppr = first.find(qn("w:pPr"))
    if ppr is not None:
        for pb in ppr.findall(qn("w:pageBreakBefore")):
            ppr.remove(pb)
    doc.save(str(dst))


def make_samples(
    original: Path,
    st: Structure,
    layout: dict[str, Any],
    outdir: Path,
    workdir: Path,
    removed_links: set[str] | None = None,
    render_pdf: bool = True,
    swaps: dict[str, Path] | None = None,
) -> list[Sample]:
    workdir.mkdir(parents=True, exist_ok=True)
    out: list[Sample] = []
    variants = [tuple(v) for v in layout["body"].get("variants", [])] or [
        (layout["body"]["size_pt"], layout["body"]["line_pt"])
    ]
    for n, (size, line) in enumerate(variants):
        label = chr(ord("A") + n)
        full = workdir / f"_sample_full_{label}.docx"
        format_book(
            original,
            full,
            st,
            layout,
            "print",
            body=(float(size), float(line)),
            removed_links=removed_links,
            swaps=swaps,
        )
        title = _choose_chapter(Document(str(full)))
        if title is None:
            break
        name = f"Sample_pages_{label}_{size:g}pt-{line:g}pt.docx"
        dst = outdir / name
        _crop(full, dst, title)
        full.unlink()
        pdf = render.to_pdf(dst, workdir) if render_pdf and render.available() else None
        out.append(Sample(label, (float(size), float(line)), dst, pdf))
    return out
