"""Print PDFs (PRD F11): the approved book file exported by LibreOffice at the
exact trim size, fonts embedded, images untouched — with the page numbers in
the table of contents and the lists set to the pages of this very PDF."""

from __future__ import annotations

import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from book_susanne import build, render
from book_susanne.checker import FAILED, PASSED, Result, _w
from book_susanne.formatter import FormatResult
from book_susanne.structure import norm

LIST_STYLES = ("toc 1", "toc 2", "table of figures")
MAX_PASSES = 3


@dataclass
class PrintPdf:
    pdf: Path
    source: Path  # the approved file with its contents page numbers set to this PDF
    renumbered: int  # contents and list entries whose page number changed
    passes: int


def _style_ids(styles: etree._Element) -> dict[str, str]:
    out = {}
    for s in styles.iter(_w("style")):
        name = s.find(_w("name"))
        if name is not None:
            out[str(s.get(_w("styleId")))] = str(name.get(_w("val"))).lower()
    return out


def _entries(docx: Path) -> FormatResult:
    """The contents and list entries of a book file, as the page lookup needs them."""
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        names = _style_ids(etree.fromstring(z.read("word/styles.xml")))
    res = FormatResult(docx, [], set(), [])
    for p in root.iter(_w("p")):
        ps = p.find(f"{_w('pPr')}/{_w('pStyle')}")
        style = names.get(str(ps.get(_w("val")))) if ps is not None else None
        h = p.find(_w("hyperlink"))
        if style not in LIST_STYLES or h is None or not h.get(_w("anchor")):
            if style == "bs gen register title" or (
                ps is not None and str(ps.get(_w("val"))).lower().startswith("bsgenregister")
            ):
                res.list_titles.append(norm("".join(t.text or "" for t in p.iter(_w("t")))))
            continue
        text = "".join(
            (t.text or "") if t.tag == _w("t") else "\t" for t in h.iter(_w("t"), _w("tab"))
        )
        title = norm(text.rpartition("\t")[0] or text)
        mark = str(h.get(_w("anchor")))
        if style == "table of figures":
            res.figure_entries.append((title, mark))
        else:
            res.toc_entries.append((1 if style == "toc 1" else 2, title, mark))
    return res


def set_page_numbers(docx: Path, pages: dict[str, int]) -> int:
    """Write `pages` (bookmark → page) into the entries' page-number runs;
    returns how many changed. Only those runs are touched."""
    with zipfile.ZipFile(docx) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    changed = 0
    out = []
    for item, data in items:
        if item.filename == "word/document.xml":
            root = etree.fromstring(data)
            for h in root.iter(_w("hyperlink")):
                mark = h.get(_w("anchor"))
                if mark not in pages:
                    continue
                ts = list(h.iter(_w("t")))
                if len(ts) < 2 or not re.fullmatch(r"\d*", (ts[-1].text or "").strip()):
                    continue
                new = str(pages[mark])
                if (ts[-1].text or "").strip() != new:
                    ts[-1].text = new
                    changed += 1
            data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        out.append((item, data))
    if changed:
        with zipfile.ZipFile(docx, "w", zipfile.ZIP_DEFLATED) as z:
            for item, data in out:
                z.writestr(item, data)
    return changed


def make(approved: Path, out_pdf: Path, work: Path) -> PrintPdf:
    """Export, look up where every entry landed, set those page numbers, and
    export again until nothing changes."""
    work.mkdir(parents=True, exist_ok=True)
    source = work / out_pdf.with_suffix(".docx").name
    shutil.copy2(approved, source)
    entries = _entries(source)
    total = passes = 0
    while True:
        passes += 1
        pdf = render.to_pdf(source, work, options=render.PRINT_OPTIONS)
        changed = set_page_numbers(source, build.page_map(pdf, entries))
        total += changed
        if not changed or passes == MAX_PASSES:
            break  # still changing after the last pass: 4.4 reports it
    shutil.move(str(pdf), out_pdf)
    return PrintPdf(out_pdf, source, total, passes)


def _without_numbers(docx: Path) -> bytes:
    """document.xml with the entries' page numbers blanked."""
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    for h in root.iter(_w("hyperlink")):
        if h.get(_w("anchor")):
            ts = list(h.iter(_w("t")))
            if len(ts) >= 2 and re.fullmatch(r"\d*", (ts[-1].text or "").strip()):
                ts[-1].text = ""
    return bytes(etree.tostring(root, method="c14n"))


def same_but_numbers(approved: Path, source: Path, renumbered: int) -> Result:
    """14.1 for the PDFs: made from exactly the approved book file — only the
    contents and list page numbers set to the PDF's own pages."""
    with zipfile.ZipFile(approved) as za, zipfile.ZipFile(source) as zb:
        names = set(za.namelist()) | set(zb.namelist())
        same_parts = all(
            n == "word/document.xml" or za.read(n) == zb.read(n)
            for n in names
            if n in za.namelist() and n in zb.namelist()
        ) and set(za.namelist()) == set(zb.namelist())
    ok = same_parts and _without_numbers(approved) == _without_numbers(source)
    return Result(
        "14.1",
        "Approved file unchanged",
        PASSED if ok else FAILED,
        True,
        (
            "made from exactly the approved book file"
            + (
                f"; {renumbered} contents/list page number(s) set to this PDF's pages"
                if renumbered
                else ""
            )
        )
        if ok
        else "the PDF's source differs from the approved book file beyond page numbers",
    )
