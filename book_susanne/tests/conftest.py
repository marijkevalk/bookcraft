"""A made-up German non-fiction manuscript with every case the tool must handle.

Built in code (no client manuscript ever enters the repo — PRD T1): manual
formatting only, like a real manuscript without heading styles.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from PIL import Image

BODY = (
    "Dies ist ein langer Absatz mit normalem Fließtext, der mehr als achtzig Zeichen "
    "hat, damit er als Haupttext zählt und die Schriftgröße des Buches bestimmt."
)


def _para(
    doc,
    text: str,
    size: float = 11,
    bold: bool = False,
    lang: str | None = None,
    line_break: bool = False,
):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.size = Pt(size)
    run.font.name = "Source Sans Pro"
    run.bold = bold
    if lang:
        el = OxmlElement("w:lang")
        el.set(qn("w:val"), lang)
        run._r.get_or_add_rPr().append(el)
    if line_break:
        run.add_break()
        p.add_run("zweite Zeile").font.size = Pt(size)
    return p


def _png(path: Path, width: int, height: int) -> Path:
    Image.new("RGB", (width, height), (200, 220, 240)).save(path)
    return path


def make_manuscript(path: Path) -> Path:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(15.24), Cm(22.86)
    # title page
    _para(doc, "Ein Testbuch über Testen", size=20)
    _para(doc, "Einfach erklärt", size=16)
    # imprint
    _para(doc, "Impressum", bold=True)
    _para(doc, "© 2026 Niemand")
    _para(doc, "Widmung", size=16, bold=True)
    _para(doc, "Für alle Tester.", size=12)
    # typed table of contents (bold 12 pt, like the real one)
    _para(doc, "Inhaltsverzeichnis", size=14, bold=True)
    for line in (
        "1. Einleitung",
        "1.1 Erster Teil",
        "2. Grundlagen",
        "2.1 Zweiter Teil veraltet",
        "Ein Kapitel das es nicht gibt",
    ):
        _para(doc, line, size=12, bold=True)
    # chapter 1
    _para(doc, "1. Einleitung", size=18, bold=True)
    _para(doc, BODY)
    _para(doc, "")  # empty paragraph used as spacing
    _para(doc, BODY, line_break=True)
    _para(doc, BODY, lang="tr-TR")
    _para(doc, "1.1 Erster Teil", size=14, bold=True)
    _para(doc, "Ein Zwischentitel", size=12, bold=True)
    _para(doc, BODY)
    _para(doc, "Wichtig ist dies", size=11, bold=True)  # uncertain
    _para(doc, BODY)
    tmp = path.parent
    doc.add_picture(str(_png(tmp / "low.png", 600, 400)), width=Cm(12.0))  # ~127 dpi
    _para(doc, "Abbildung 1.1: Ein Bild mit Bildunterschrift", size=11, bold=True)
    _para(doc, "Eigene Darstellung. Quelle: Testdaten", size=8)
    doc.add_picture(str(_png(tmp / "wide.png", 3000, 1500)), width=Cm(14.0))  # wider, no caption
    _para(doc, BODY)
    table = doc.add_table(rows=3, cols=2)
    for r, row in enumerate(table.rows):
        for c, cell in enumerate(row.cells):
            cell.text = f"Zelle {r}.{c}"
    second = doc.add_table(rows=2, cols=2)  # numbered as a figure by the author
    second.cell(0, 0).text = "Jahr 1"
    _para(doc, "Abbildung 1.2: Eine Tabelle mit Abbildungs-Unterschrift", size=11, bold=True)
    # chapter 2 — set at another size (inconsistency)
    _para(doc, "2. Grundlagen", size=20, bold=True)
    _para(doc, BODY)
    doc.add_picture(str(_png(tmp / "part1.png", 2000, 1000)), width=Cm(12.0))
    doc.add_picture(str(_png(tmp / "part2.png", 2000, 1000)), width=Cm(12.0))
    _para(doc, "Abbildung: Zwei Teile, keine Nummer", size=11, bold=True)
    _para(doc, "2.1 Zweiter Teil", size=14, bold=True)
    _para(doc, BODY)
    _para(doc, "2.1.1 Dritte Ebene", size=14, bold=True)  # third level: uncertain
    _para(doc, BODY)
    _para(doc, "Glossar", size=18, bold=True)
    glossary = doc.add_table(rows=2, cols=2)  # a list: needs no title
    glossary.cell(0, 0).text = "Begriff"
    doc.save(str(path))
    return path


@pytest.fixture
def manuscript(tmp_path: Path) -> Path:
    return make_manuscript(tmp_path / "testbuch.docx")
