"""The checker (PRD F8, Appendix A): a correct output passes every check, and
every check fails on a deliberately broken output. A check that cannot fail
proves nothing (PRD T1, level 1)."""

from __future__ import annotations

import copy
import shutil
import zipfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.paragraph import Paragraph
from lxml import etree

from book_susanne import checker, docxread, formatter, structure
from book_susanne.project import load_profile
from book_susanne.structure import LEVEL, norm

ANSWERS = {"Wichtig ist dies": "text", "2.1.1 Dritte Ebene": "subchapter"}
STYLE = {
    "chapter": "Heading 1",
    "part": "Heading 1",
    "subchapter": "Heading 2",
    "subheading": "Heading 3",
}
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _setup(manuscript: Path) -> tuple[structure.Structure, dict[str, Any]]:
    layout = load_profile()
    st = structure.detect(docxread.read(manuscript), layout["labels"]["de"], ANSWERS)
    return st, layout


def make_baseline(manuscript: Path, out: Path) -> Path:
    """What a correct formatter minimally produces: heading styles, the typed
    table of contents and empty paragraphs removed, images fitted, header rows
    repeating, picture compression off."""
    st, layout = _setup(manuscript)
    doc = Document(str(manuscript))
    children = list(doc.element.body.iterchildren())
    for h in st.headings:
        Paragraph(children[h.idx], doc._body).style = STYLE[h.kind]
    gone = set(st.toc_entries) | ({st.toc_title} if st.toc_title is not None else set())
    for idx in gone:
        doc.element.body.remove(children[idx])
    for el in list(doc.element.body.iterchildren()):
        if (
            el.tag == qn("w:p")
            and not "".join(el.itertext()).strip()
            and not el.findall(f".//{qn('w:drawing')}")
            and not el.findall(f".//{qn('w:pict')}")
        ):
            doc.element.body.remove(el)
    pg = layout["page"]
    text_w = Cm(pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"])
    for ext in doc.element.body.iter(f"{{{WP}}}extent"):
        cx, cy = int(ext.get("cx")), int(ext.get("cy"))
        if cx > text_w:
            ext.set("cx", str(int(text_w)))
            ext.set("cy", str(int(cy * text_w / cx)))
            for a_ext in ext.getparent().iter(f"{{{A}}}ext"):
                a_ext.set("cx", str(int(text_w)))
                a_ext.set("cy", str(int(cy * text_w / cx)))
    for tbl in doc.tables:
        if len(tbl.rows) > 1:
            trpr = tbl.rows[0]._tr.get_or_add_trPr()
            trpr.append(etree.SubElement(trpr, qn("w:tblHeader")))
    etree.SubElement(doc.settings.element, qn("w:doNotAutoCompressPictures"))
    doc.save(str(out))
    return out


def context(manuscript: Path, **kw: Any) -> tuple[checker.Context, list[tuple[int, str]], set[str]]:
    st, layout = _setup(manuscript)
    d = docxread.read(manuscript)
    text = {p.idx: norm(p.text) for p in d.paragraphs}
    removed = ([text[st.toc_title]] if st.toc_title else []) + [text[i] for i in st.toc_entries]
    expected = [(LEVEL[h.kind], h.text) for h in st.headings]
    styled = {h.text for h in st.headings}
    return checker.Context("print", layout, removed_paragraphs=removed, **kw), expected, styled


def run(manuscript: Path, output: Path, **kw: Any) -> dict[str, checker.Result]:
    ctx, expected, styled = context(manuscript, **kw)
    return {r.id: r for r in checker.run(manuscript, output, ctx, expected, styled)}


@pytest.fixture
def baseline(manuscript: Path, tmp_path: Path) -> Path:
    return make_baseline(manuscript, tmp_path / "baseline.docx")


def test_a_correct_output_passes_every_check(manuscript: Path, baseline: Path) -> None:
    results = run(manuscript, baseline)
    failed = {k: (r.detail, r.items[:2]) for k, r in results.items() if r.status != checker.PASSED}
    assert not failed
    assert checker.gate_ok(list(results.values()))


# --- deliberately broken outputs ------------------------------------------------


def _para_with(doc: Any, needle: str) -> Any:
    return next(p for p in doc.paragraphs if needle in p.text)


def _run_with(doc: Any, needle: str) -> Any:
    return next(r for p in doc.paragraphs for r in p.runs if needle in r.text)


def change_word(doc: Any) -> None:
    r = _run_with(doc, "langer Absatz")
    r.text = r.text.replace("langer", "kurzer", 1)


def delete_word(doc: Any) -> None:
    r = _run_with(doc, "langer Absatz")
    r.text = r.text.replace("langer ", "", 1)


def change_number(doc: Any) -> None:
    r = _run_with(doc, "© 2026")
    r.text = r.text.replace("2026", "2027")


def double_space(doc: Any) -> None:
    r = _run_with(doc, "langer Absatz")
    r.text = r.text.replace("langer Absatz", "langer  Absatz", 1)


def swap_paragraphs(doc: Any) -> None:
    p = _para_with(doc, "Ein Satz mit Fußnote")._p
    nxt = p.getnext()
    p.addprevious(copy.deepcopy(nxt))
    nxt.getparent().remove(nxt)


def drop_italic(doc: Any) -> None:
    _run_with(doc, "kursivem").italic = False


def add_bold(doc: Any) -> None:
    _run_with(doc, "Ein Satz mit ").bold = True


def drop_superscript(doc: Any) -> None:
    run = next(r for p in doc.paragraphs for r in p.runs if r.text == "2" and r.font.superscript)
    run.font.superscript = False


def hide_text(doc: Any) -> None:
    r = _run_with(doc, "Ein Satz mit ")
    etree.SubElement(r._r.get_or_add_rPr(), qn("w:vanish"))


def tracked_change(doc: Any) -> None:
    r = _run_with(doc, "Ein Satz mit ")._r
    ins = etree.Element(qn("w:ins"))
    ins.set(qn("w:id"), "99")
    ins.set(qn("w:author"), "x")
    r.addprevious(ins)
    ins.append(r)


def add_line_break(doc: Any) -> None:
    _run_with(doc, "Ein Satz mit ").add_break()


def change_heading(doc: Any) -> None:
    r = _run_with(doc, "Erster Teil")
    r.text = r.text.replace("Erster", "Erste")


def drop_list(doc: Any) -> None:
    _para_with(doc, "Punkt eins").style = "Normal"


def remove_image(doc: Any) -> None:
    p = next(p for p in doc.paragraphs if p._p.findall(f".//{qn('w:drawing')}"))
    p._p.getparent().remove(p._p)


def _first_extent(doc: Any) -> Any:
    return next(doc.element.body.iter(f"{{{WP}}}extent"))


def distort_image(doc: Any) -> None:
    ext = _first_extent(doc)
    ext.set("cy", str(int(ext.get("cy")) * 2))


def widen_image(doc: Any) -> None:
    ext = _first_extent(doc)
    ext.set("cx", str(int(ext.get("cx")) * 2))
    ext.set("cy", str(int(ext.get("cy")) * 2))


def move_image(doc: Any) -> None:
    p = next(p for p in doc.paragraphs if p._p.findall(f".//{qn('w:drawing')}"))._p
    nxt = p.getnext()
    nxt.addnext(copy.deepcopy(p))
    p.getparent().remove(p)


def change_alt_text(doc: Any) -> None:
    next(doc.element.body.iter(f"{{{WP}}}docPr")).set("descr", "invented")


def duplicate_drawing_ids(doc: Any) -> None:
    prs = list(doc.element.body.iter(f"{{{WP}}}docPr"))
    prs[1].set("id", prs[0].get("id"))


def exact_spacing_on_image(doc: Any) -> None:
    p = next(p for p in doc.paragraphs if p._p.findall(f".//{qn('w:drawing')}"))
    p.paragraph_format.line_spacing = Pt(14)


def replace_image_file(doc: Any) -> None:
    blip = next(doc.element.body.iter(f"{{{A}}}blip"))
    part = doc.part.related_parts[blip.get(qn("r:embed"))]
    part._blob = part.blob + b"\0"


def change_cell(doc: Any) -> None:
    doc.tables[0].cell(1, 1).text = "geändert"


def remove_row(doc: Any) -> None:
    tr = doc.tables[0].rows[2]._tr
    tr.getparent().remove(tr)


def drop_header_repeat(doc: Any) -> None:
    for el in doc.tables[0].rows[0]._tr.iter(qn("w:tblHeader")):
        el.getparent().remove(el)


def remove_link(doc: Any) -> None:
    h = next(doc.element.body.iter(qn("w:hyperlink")))
    for r in list(h):
        h.addprevious(r)
    h.getparent().remove(h)


def remove_footnote_mark(doc: Any) -> None:
    ref = next(doc.element.body.iter(qn("w:footnoteReference")))
    ref.getparent().getparent().remove(ref.getparent())


def change_footnote(doc: Any) -> None:
    part = next(r.target_part for r in doc.part.rels.values() if r.reltype.endswith("/footnotes"))
    part._blob = part.blob.replace(b"2025", b"2024")


def change_equation(doc: Any) -> None:
    t = next(doc.element.body.iter("{http://schemas.openxmlformats.org/officeDocument/2006/math}t"))
    t.text = "a+b=d"


def change_text_box(doc: Any) -> None:
    box = next(doc.element.body.iter(qn("w:txbxContent")))
    next(box.iter(qn("w:t"))).text = "Kiste"


def remove_shape(doc: Any) -> None:
    pict = next(doc.element.body.iter(qn("w:pict")))
    pict.getparent().getparent().remove(pict.getparent())


def change_symbol_font(doc: Any) -> None:
    sym = next(doc.element.body.iter(qn("w:sym")))
    rfonts = sym.getparent().find(f"{qn('w:rPr')}/{qn('w:rFonts')}")
    rfonts.set(qn("w:ascii"), "Source Sans Pro")


def broken_reference(doc: Any) -> None:
    doc.add_paragraph("Fehler! Verweisquelle konnte nicht gefunden werden.")


def link_to_missing_bookmark(doc: Any) -> None:
    p = _para_with(doc, "Mehr dazu")._p
    h = etree.SubElement(p, qn("w:hyperlink"))
    h.set(qn("w:anchor"), "_Ref_nirgendwo")


def compression_on(doc: Any) -> None:
    for el in doc.settings.element.iter(qn("w:doNotAutoCompressPictures")):
        el.getparent().remove(el)


MUTATIONS: list[tuple[str, Callable[[Any], None], set[str]]] = [
    ("change a word", change_word, {"1.1", "1.2"}),
    ("delete a word", delete_word, {"1.1", "1.3"}),
    ("change a number", change_number, {"1.2", "1.4"}),
    ("add a double space", double_space, {"1.2.3"}),
    ("swap two paragraphs", swap_paragraphs, {"1.5"}),
    ("hide text", hide_text, {"1.6"}),
    ("tracked change", tracked_change, {"1.6"}),
    ("change an equation", change_equation, {"1.8"}),
    ("change a text box", change_text_box, {"1.7"}),
    ("add a line break", add_line_break, {"1.12"}),
    ("drop an italic", drop_italic, {"2.1"}),
    ("add a bold", add_bold, {"2.2"}),
    ("drop a superscript", drop_superscript, {"2.4"}),
    ("change a symbol font", change_symbol_font, {"2.7"}),
    ("change a heading", change_heading, {"3.2"}),
    ("lose a list", drop_list, {"5.1"}),
    ("remove an image", remove_image, {"6.1"}),
    ("replace an image file", replace_image_file, {"6.2"}),
    ("move an image", move_image, {"6.3"}),
    ("distort an image", distort_image, {"6.4"}),
    ("image too wide", widen_image, {"6.5.1"}),
    ("compression on", compression_on, {"6.8"}),
    ("exact spacing clips an image", exact_spacing_on_image, {"6.9"}),
    ("change alt text", change_alt_text, {"6.11"}),
    ("remove a shape", remove_shape, {"6.12"}),
    ("change a cell", change_cell, {"8.3"}),
    ("remove a row", remove_row, {"8.2"}),
    ("header row not repeated", drop_header_repeat, {"8.4"}),
    ("change a footnote", change_footnote, {"9.2"}),
    ("lose a footnote mark", remove_footnote_mark, {"9.3"}),
    ("remove a link", remove_link, {"10.1"}),
    ("broken reference text", broken_reference, {"10.3"}),
    ("link to a missing bookmark", link_to_missing_bookmark, {"10.4"}),
    ("duplicate drawing ids", duplicate_drawing_ids, {"14.2.4"}),
]


@pytest.mark.parametrize("name,mutate,expected", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_each_check_catches_its_error(
    name: str,
    mutate: Callable[[Any], None],
    expected: set[str],
    manuscript: Path,
    baseline: Path,
    tmp_path: Path,
) -> None:
    doc = Document(str(baseline))
    mutate(doc)
    broken = tmp_path / "broken.docx"
    doc.save(str(broken))
    results = run(manuscript, broken)
    failed = {k for k, r in results.items() if r.status != checker.PASSED}
    assert expected <= failed, f"{name}: expected {expected} to fail, failed {failed}"


def test_a_link_removed_on_purpose_passes(manuscript: Path, baseline: Path, tmp_path: Path) -> None:
    doc = Document(str(baseline))
    remove_link(doc)
    out = tmp_path / "nolink.docx"
    doc.save(str(out))
    results = run(manuscript, out, removed_links={"https://example.org/quelle"})
    assert results["10.1"].status == checker.PASSED


def _zip_edit(
    src: Path,
    dst: Path,
    edit: Callable[[str, bytes], bytes | None],
    extra: dict[str, bytes] | None = None,
) -> None:
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            data = edit(item.filename, zin.read(item.filename))
            if data is not None:
                zout.writestr(item, data)
        for name, data in (extra or {}).items():
            zout.writestr(name, data)


def test_file_checks_catch_a_broken_package(
    manuscript: Path, baseline: Path, tmp_path: Path
) -> None:
    bad_rel = tmp_path / "badrel.docx"
    _zip_edit(
        baseline,
        bad_rel,
        lambda n, d: (
            d.replace(b"media/image1", b"media/nothere")
            if n == "word/_rels/document.xml.rels"
            else d
        ),
    )
    assert {r.id: r for r in checker.check_valid(bad_rel)}["14.2.2"].status == checker.FAILED
    no_type = tmp_path / "notype.docx"
    _zip_edit(baseline, no_type, lambda n, d: d, extra={"word/stray.xyz": b"x"})
    assert {r.id: r for r in checker.check_valid(no_type)}["14.2.3"].status == checker.FAILED
    broken_zip = tmp_path / "broken.docx"
    broken_zip.write_bytes(baseline.read_bytes()[:500])
    assert checker.check_valid(broken_zip)[0].status == checker.FAILED


def test_coverage_names_what_it_cannot_read(manuscript: Path, tmp_path: Path) -> None:
    odd = tmp_path / "odd.docx"
    shutil.copy(manuscript, odd)
    doc = Document(str(odd))
    doc.element.body.insert(0, etree.Element(qn("w:altChunk")))
    doc.save(str(odd))
    r = checker.check_coverage(odd)
    assert r.status == checker.FAILED and "altChunk" in r.detail
    assert checker.check_coverage(manuscript).status == checker.PASSED


def test_ebook_mode_line_breaks_become_paragraphs(
    manuscript: Path, baseline: Path, tmp_path: Path
) -> None:
    doc = Document(str(baseline))
    # the e-book conversion splits line breaks into paragraphs — except in list
    # items, which keep theirs so the text stays under its bullet (2026-11-30)
    formatter._ebook_paragraphs(doc, Counter())
    out = tmp_path / "ebook.docx"
    doc.save(str(out))
    ctx, _, _ = context(manuscript)
    ctx.mode = "ebook"
    results = {
        r.id: r
        for r in checker.check_text(checker.text_stream(manuscript), checker.text_stream(out), ctx)
    }
    assert results["1.1"].status == checker.PASSED, results["1.1"].items
    assert results["1.5"].status == checker.PASSED, results["1.5"].items


def test_join_soft_breaks_rules() -> None:
    from book_susanne.structure import join_soft_breaks

    # mid-sentence: before ends on a lowercase word or digit -> joined
    assert join_soft_breaks("mit einem EBITDA von \n10 Mio.") == "mit einem EBITDA von 10 Mio."
    # a word divided at the line end joins directly
    assert join_soft_breaks("durch Black-\nstone Group") == "durch Black-stone Group"
    # finished text before the break stays: quote attribution
    t = "\u201eEin Zitat.\u201c\nAnonymes Zitat"
    assert join_soft_breaks(t) == t
    # a header-like line (capitalised, no punctuation) keeps its break
    t = "Pensionsfonds\nSie verwalten die Altersvorsorge."
    assert join_soft_breaks(t) == t
    # a break after a comma is always mid-sentence
    assert (
        join_soft_breaks("beispielsweise Freshfields, \nPoellath oder Noerr.")
        == "beispielsweise Freshfields, Poellath oder Noerr."
    )
    # an italic break is kept regardless of the text rule
    t = "und kein\nEnde mit mehr"
    assert join_soft_breaks(t, [True]) == t
    assert join_soft_breaks(t, [False]) == "und kein Ende mit mehr"
