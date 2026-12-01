"""A made-up German non-fiction manuscript with every case the tool must handle.

Built in code (no client manuscript ever enters the repo — PRD T1): manual
formatting only, like a real manuscript without heading styles.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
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


M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
V_NS = "urn:schemas-microsoft-com:vml"
FOOTNOTES = (
    f"<w:footnotes {nsdecls('w')}>"
    '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
    '<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/>'
    "</w:r></w:p></w:footnote>"
    '<w:footnote w:id="1"><w:p><w:r><w:t>Eine Fußnote mit Quelle 2025.</w:t></w:r></w:p>'
    "</w:footnote></w:footnotes>"
)


def _extras(doc) -> None:
    """Italic, superscript, a list, a link, a footnote, an equation, a text box
    and a symbol character — everything the checker must see."""
    p = doc.add_paragraph()
    for text, kw in (
        ("Ein Satz mit ", {}),
        ("kursivem", {"italic": True}),
        (" Wort und m", {}),
        ("2", {"superscript": True}),
        (".", {}),
    ):
        run = p.add_run(text)
        run.font.size = Pt(11)
        run.italic = kw.get("italic")
        if kw.get("superscript"):
            run.font.superscript = True
    for item in ("Punkt eins", "Punkt zwei"):
        doc.add_paragraph(item, style="List Bullet")
    p = doc.add_paragraph("Mehr dazu: ")
    rid = p.part.relate_to("https://example.org/quelle", RT.HYPERLINK, is_external=True)
    p._p.append(
        parse_xml(
            f'<w:hyperlink {nsdecls("w", "r")} r:id="{rid}"><w:r><w:t>example.org</w:t></w:r></w:hyperlink>'
        )
    )
    part = Part(
        PackURI("/word/footnotes.xml"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
        FOOTNOTES.encode(),
        doc.part.package,
    )
    doc.part.relate_to(part, RT.FOOTNOTES)
    p = doc.add_paragraph("Ein Satz mit Fußnote.")
    p._p.append(parse_xml(f'<w:r {nsdecls("w")}><w:footnoteReference w:id="1"/></w:r>'))
    p = doc.add_paragraph("Formel: ")
    p._p.append(parse_xml(f'<m:oMath xmlns:m="{M_NS}"><m:r><m:t>a+b=c</m:t></m:r></m:oMath>'))
    p = doc.add_paragraph()
    p._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")} xmlns:v="{V_NS}"><w:pict><v:shape style="width:100pt;height:30pt">'
            "<v:textbox><w:txbxContent><w:p><w:r><w:t>Kasten</w:t></w:r></w:p></w:txbxContent>"
            "</v:textbox></v:shape></w:pict></w:r>"
        )
    )
    p = doc.add_paragraph("Pfeil ")
    p._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:rPr><w:rFonts w:ascii="Wingdings" w:hAnsi="Wingdings"/></w:rPr>'
            '<w:sym w:font="Wingdings" w:char="F0E0"/></w:r>'
        )
    )
    # what real manuscripts do with line breaks (the e-book splits them, 0.5):
    # a list item with its explanation on a second line,
    item = doc.add_paragraph("Begriff", style="List Bullet")
    item.add_run().add_break()
    item.add_run("Die Erklärung des Begriffs auf der zweiten Zeile.")
    # a new line that starts with a symbol, then a space,
    p = doc.add_paragraph("Zwei Arten:")
    p.add_run().add_break()
    p._p.append(
        parse_xml(
            f'<w:r {nsdecls("w")}><w:rPr><w:rFonts w:ascii="Wingdings" w:hAnsi="Wingdings"/></w:rPr>'
            '<w:sym w:font="Wingdings" w:char="F0E0"/></w:r>'
        )
    )
    p.add_run(" die erste Art mit Pfeil davor.")


def make_manuscript(path: Path) -> Path:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(15.24), Cm(22.86)
    # title page — the blank line positions the title and must survive formatting
    _para(doc, "", size=20)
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
    _extras(doc)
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
    table.cell(2, 1).paragraphs[0].add_run().add_break()  # a break inside a cell
    table.cell(2, 1).paragraphs[0].add_run("zweite Zeile")
    second = doc.add_table(rows=2, cols=2)  # numbered as a figure by the author
    second.cell(0, 0).text = "Jahr 1"
    _para(doc, "Abbildung 1.2: Eine Tabelle mit Abbildungs-Unterschrift", size=11, bold=True)
    # chapter 2 — set at another size (inconsistency)
    _para(doc, "2. Grundlagen", size=20, bold=True)
    _para(doc, BODY)
    doc.add_picture(str(_png(tmp / "part1.png", 2000, 1000)), width=Cm(12.0))
    doc.add_picture(str(_png(tmp / "part2.png", 2000, 1000)), width=Cm(12.0))
    p = _para(doc, "Abbildung: Zwei Teile, keine Nummer", size=11, bold=True)
    p.add_run().add_break()  # the source after a line break, inside the caption
    src = p.add_run("Quelle: Eigene Darstellung")
    src.italic, src.font.size = True, Pt(8)
    _para(doc, "2.1 Zweiter Teil", size=14, bold=True)
    p = _para(doc, BODY)
    p.add_run().add_picture(str(_png(tmp / "inline.png", 400, 400)), width=Cm(1.0))  # in the text
    _para(doc, "2.1.1 Dritte Ebene", size=14, bold=True)  # third level: subheading
    _para(doc, BODY)
    _para(doc, "Glossar", size=18, bold=True)
    glossary = doc.add_table(rows=2, cols=2)  # a list: needs no title
    glossary.cell(0, 0).text = "Begriff"
    # text, two line breaks, then a small image in the same paragraph (last, so
    # the other images keep their order)
    p = doc.add_paragraph("Ein Satz vor einem kleinen Bild:")
    p.add_run().add_break()
    p.add_run().add_break()
    p.add_run().add_picture(str(_png(tmp / "dot.png", 300, 300)), width=Cm(1.0))
    # Word's own page-number block in the footer (a content control with a frame)
    ftr = doc.sections[0].footer._element
    for p in list(ftr):
        ftr.remove(p)
    ftr.append(
        parse_xml(
            f"<w:sdt {nsdecls('w')}><w:sdtPr><w:docPartObj>"
            '<w:docPartGallery w:val="Page Numbers (Bottom of Page)"/><w:docPartUnique/>'
            "</w:docPartObj></w:sdtPr><w:sdtContent><w:p><w:pPr>"
            '<w:framePr w:wrap="none" w:vAnchor="text" w:hAnchor="margin" w:xAlign="outside"/>'
            '</w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> PAGE '
            '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>2</w:t>'
            '</w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>'
        )
    )
    doc.save(str(path))
    return path


@pytest.fixture(autouse=True)
def _error_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never write into the server's error log."""
    monkeypatch.setenv("BOOK_SUSANNE_ERROR_LOG", str(tmp_path / "errors.log"))


@pytest.fixture
def manuscript(tmp_path: Path) -> Path:
    return make_manuscript(tmp_path / "testbuch.docx")
