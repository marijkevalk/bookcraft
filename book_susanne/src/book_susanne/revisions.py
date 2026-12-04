"""Accepting tracked changes (2026-12-04): a manuscript full of unaccepted
Word revisions holds two truths at once — the stored original becomes the
document as Word shows it, so every pass and check reads one truth."""

from __future__ import annotations

import zipfile
from pathlib import Path

from lxml import etree

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _q(name: str) -> str:
    return W + name


def accept_tracked_changes(path: Path) -> int:
    """Accept every tracked change in the docx, in place. Returns how many
    revision elements were resolved (0 means the file was left untouched)."""
    with zipfile.ZipFile(path) as zin:
        raw = zin.read("word/document.xml")
        if b"<w:ins " not in raw and b"<w:del " not in raw and b"PrChange" not in raw:
            return 0
        items = {i.filename: zin.read(i.filename) for i in zin.infolist()}
        order = [i.filename for i in zin.infolist()]
    doc = etree.fromstring(raw)
    n = 0
    for tag in ("del", "moveFrom"):
        for el in doc.findall(f".//{_q(tag)}"):
            parent = el.getparent()
            if parent is None:
                continue
            n += 1
            if parent.tag == _q("trPr"):
                tr = parent.getparent()
                row_parent = tr.getparent() if tr is not None else None
                if tr is not None and row_parent is not None:
                    row_parent.remove(tr)
            else:
                parent.remove(el)
    for tag in ("ins", "moveTo"):
        for el in doc.findall(f".//{_q(tag)}"):
            parent = el.getparent()
            if parent is None:
                continue
            n += 1
            if parent.tag in (_q("trPr"), _q("rPr")):
                parent.remove(el)
                continue
            idx = list(parent).index(el)
            for child in reversed(list(el)):
                parent.insert(idx, child)
            parent.remove(el)
    for tag in (
        "rPrChange",
        "pPrChange",
        "sectPrChange",
        "tblPrChange",
        "tcPrChange",
        "trPrChange",
        "numberingChange",
    ):
        for el in doc.findall(f".//{_q(tag)}"):
            par = el.getparent()
            if par is not None:
                par.remove(el)
                n += 1
    # a deleted paragraph mark merges the paragraph with the next one
    for p in list(doc.iter(_q("p"))):
        ppr = p.find(_q("pPr"))
        rpr = ppr.find(_q("rPr")) if ppr is not None else None
        if rpr is None or rpr.find(_q("del")) is None:
            continue
        mark = rpr.find(_q("del"))
        if mark is not None:
            rpr.remove(mark)
        n += 1
        nxt = p.getnext()
        if nxt is not None and nxt.tag == _q("p"):
            for child in list(nxt):
                if child.tag != _q("pPr"):
                    p.append(child)
            par = nxt.getparent()
            if par is not None:
                par.remove(nxt)
    for tag in ("moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd"):
        for el in doc.findall(f".//{_q(tag)}"):
            par = el.getparent()
            if par is not None:
                par.remove(el)
    items["word/document.xml"] = etree.tostring(
        doc, xml_declaration=True, encoding="UTF-8", standalone=True
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zout:
        for name in order:
            zout.writestr(name, items[name])
    return n
