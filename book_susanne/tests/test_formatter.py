"""The formatter (step 3): the formatted made-up manuscript passes every check
that runs without LibreOffice, and the layout is what the PRD agreed."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import click
import pytest
from click.testing import CliRunner
from docx import Document
from docx.oxml.ns import qn

from book_susanne import checker, checks_more, docxread, formatter, samples, structure
from book_susanne.cli import _body_choice, cli
from book_susanne.project import load_profile

ANSWERS = {"Wichtig ist dies": "text", "2.1.1 Dritte Ebene": "subchapter"}


@pytest.fixture
def formatted(manuscript: Path, tmp_path: Path):
    layout = load_profile()
    st = structure.detect(docxread.read(manuscript), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "preview.docx"
    res = formatter.format_book(manuscript, out, st, layout, "print")
    return manuscript, out, res, layout, st


def _ctx(res, layout, mode: str = "print") -> checker.Context:
    return checker.Context(
        mode,
        layout,
        removed_paragraphs=res.removed_paragraphs,
        number_tabs=res.number_tabs,
        split_sources=res.split_sources,
    )


def test_formatted_book_passes_every_content_check(formatted) -> None:
    original, out, res, layout, _ = formatted
    results = checker.run(original, out, _ctx(res, layout), res.headings, res.styled)
    failed = [(r.id, r.detail, r.items[:2]) for r in results if r.status == checker.FAILED]
    assert not failed
    assert checker.gate_ok(results)


def test_layout_checks(formatted) -> None:
    original, out, res, layout, _ = formatted
    ctx = _ctx(res, layout)
    toc = checker.check_toc(out, res.headings, ctx, rendered=False)
    assert next(r for r in toc if r.id == "4.4").status == checker.NOT_RUN  # never a silent pass
    results = toc + checker.check_print_layout(out, ctx)
    results += [
        checks_more.check_fields(original, out),
        checks_more.check_marks(original, out),
        checks_more.check_headers_footers(original, out),
        checks_more.check_numbering(original, out),
        *checks_more.check_tables_more(out),
        checks_more.check_placement(out),
    ]
    failed = [(r.id, r.detail) for r in results if r.status == checker.FAILED]
    assert not failed


def test_headings_toc_and_captions(formatted) -> None:
    _, out, res, _, _ = formatted
    assert (1, "1. Einleitung") in res.headings
    assert (2, "2.1.1 Dritte Ebene") in res.headings  # answered: subchapter
    assert all(t != "Wichtig ist dies" for _, t in res.headings)  # answered: text
    # the typed table of contents is gone; the generated one lists the headings
    doc = docxread.read(out)
    toc = [p.text.rsplit("\t", 1)[0] for p in doc.paragraphs if p.style.lower() == "toc 1"]
    assert toc == [t for lv, t in res.headings if lv == 1]
    assert "Ein Kapitel das es nicht gibt" in res.removed_paragraphs
    # "Abbildung 1.1" under chapter 1 becomes a SEQ field showing the same number
    assert res.captions_numbered >= 1
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert "SEQ Abbildung" in xml
    assert "\\r 1" in xml and "\\s 1" not in xml  # explicit restart: LibreOffice ignores \s
    # a source after a line break in a caption is now its own line (0.16)
    ps = Document(str(out)).paragraphs
    n = next(i for i, p in enumerate(ps) if p.text.startswith("Abbildung: Zwei Teile"))
    assert ps[n].text == "Abbildung: Zwei Teile, keine Nummer"
    assert ps[n + 1].text == "Quelle: Eigene Darstellung"
    assert ps[n + 1].style.name == "BS Caption Source"
    assert "Quelle: Eigene Darstellung" in res.split_sources
    # the caption keeps with its source line, so the image block never splits
    assert ps[n].paragraph_format.keep_with_next is True
    # no dot leaders in the table of contents or the lists
    styles = zipfile.ZipFile(out).read("word/styles.xml").decode()
    assert 'w:leader="dot"' not in styles
    # the title page keeps its blank-line layout; the checker does not count it
    assert ps[0].text == "" and ps[1].text == "Ein Testbuch über Testen"
    assert checker.spacing_paragraphs(out) == 0


def test_one_page_number_per_footer(formatted) -> None:
    _, out, _, _, _ = formatted
    doc = Document(str(out))
    main = doc.sections[-1]
    for footer in (main.footer, main.even_page_footer):
        instr = [i.text for i in footer._element.iter(qn("w:instrText"))]
        assert [i.split()[0] for i in instr if i and i.split()] == ["PAGE"]
        assert footer._element.find(qn("w:sdt")) is None  # Word's own block is gone


def test_trailing_colon_removed_from_heading(manuscript: Path, tmp_path: Path) -> None:
    from docx.shared import Pt

    doc = Document(str(manuscript))
    p = doc.add_paragraph()
    r = p.add_run("Noch ein Punkt:")
    r.bold = True
    r.font.size = Pt(12)
    txt = doc.add_paragraph("Etwas Text unter dem Punkt.")
    anchor = next(q for q in doc.paragraphs if q.text == "Wichtig ist dies")
    anchor._p.addnext(txt._p)
    anchor._p.addnext(p._p)
    src = tmp_path / "m.docx"
    doc.save(str(src))
    layout = load_profile()
    st = structure.detect(docxread.read(src), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "out.docx"
    res = formatter.format_book(src, out, st, layout, "print")
    assert "Noch ein Punkt:" in res.colon_headings and res.changes["0.21"] == 1
    assert (3, "Noch ein Punkt") in res.headings
    assert all(p.text != "Noch ein Punkt:" for p in Document(str(out)).paragraphs)
    ctx = checker.Context(
        "print",
        layout,
        removed_paragraphs=res.removed_paragraphs,
        number_tabs=res.number_tabs,
        colon_headings=res.colon_headings,
        split_sources=res.split_sources,
    )
    results = checker.run(src, out, ctx, res.headings, res.styled)
    failed = [(r.id, r.detail) for r in results if r.status == checker.FAILED]
    assert not failed
    # the emphasis checks line the characters up despite the removed colon
    by_id = {r.id: r for r in results}
    for cid in ("2.1", "2.2"):
        assert by_id[cid].status == checker.PASSED, (cid, by_id[cid].detail)


def test_letter_block_keeps_rhythm(manuscript: Path, tmp_path: Path) -> None:
    doc = Document(str(manuscript))
    els = []
    for t in ("Betreff: Test", "", "Sehr geehrte Frau X,", "", "viele Grüße", "Max"):
        p = doc.add_paragraph()
        p.add_run(t).italic = True
        els.append(p._p)
    anchor = next(q for q in doc.paragraphs if q.text == "Wichtig ist dies")
    for e in reversed(els):
        anchor._p.addnext(e)
    src = tmp_path / "m.docx"
    doc.save(str(src))
    layout = load_profile()
    st = structure.detect(docxread.read(src), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "out.docx"
    formatter.format_book(src, out, st, layout, "print")
    d2 = Document(str(out))
    ps = d2.paragraphs
    i = next(n for n, p in enumerate(ps) if p.text == "Betreff: Test")
    # the letter keeps the manuscript's blank-line rhythm and holds together
    assert ps[i + 1].text == ""  # its blank line survives
    fmt = ps[i].paragraph_format
    assert fmt.space_after.pt == 0 and fmt.keep_with_next


def test_title_page_and_inline_image(formatted) -> None:
    _, out, _, _, _ = formatted
    doc = Document(str(out))
    title = next(p for p in doc.paragraphs if p.text == "Ein Testbuch über Testen")
    sp = title._p.find(f"{qn('w:pPr')}/{qn('w:spacing')}")
    assert sp is not None and sp.get(qn("w:lineRule")) == "auto"  # large type: no overlap
    inline = next(
        p
        for p in doc.paragraphs
        if p._p.find(f".//{qn('w:drawing')}") is not None and p.text.strip()
    )
    assert inline.style.name == "Normal"  # running text with an image stays body text


def test_reproducible(formatted, tmp_path: Path) -> None:
    original, out, _, layout, st = formatted
    again = tmp_path / "again.docx"
    formatter.format_book(original, again, st, layout, "print")
    assert checks_more.check_reproducible(out, again).status == checker.PASSED


def test_sample_pages(manuscript: Path, tmp_path: Path) -> None:
    layout = load_profile()
    st = structure.detect(docxread.read(manuscript), layout["labels"]["de"], ANSWERS)
    made = samples.make_samples(manuscript, st, layout, tmp_path, tmp_path / "w", render_pdf=False)
    assert [s.body for s in made] == [(11.0, 16.0), (10.5, 14.0), (11.0, 15.0)]
    for s in made:
        doc = Document(str(s.docx))
        assert doc.styles["Normal"].font.size.pt == s.body[0]
        body = doc.element.body
        assert body.find(f".//{qn('w:drawing')}") is not None
        assert body.find(qn("w:tbl")) is not None
        assert "Testbuch" not in "".join(t.text or "" for t in body.iter(qn("w:t")))  # an excerpt


def test_preview_command(manuscript: Path, tmp_path: Path) -> None:
    run = CliRunner()
    book = tmp_path / "book"
    assert run.invoke(cli, ["init", str(manuscript), "--book", str(book)]).exit_code == 0
    # Uncertain lines no longer block: the tool picks the best kind itself.
    first = run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"])
    assert first.exit_code == 0, first.output
    assert "decided by the tool" in first.output
    auto = book / "rounds" / "round-001"
    decisions = json.loads((auto / "checks.json").read_text())["Structure preview"]
    d31 = next(c for c in decisions if c["id"] == "3.1")
    assert d31["status"] == "passed" and "chosen by the tool" in d31["detail"]
    # An answer still overrides a pick; with every line answered nothing is uncertain.
    for line, kind in ANSWERS.items():
        assert run.invoke(cli, ["answer", "--book", str(book), line, kind]).exit_code == 0
    res = run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    out = book / "rounds" / "round-002"
    names = {p.name for p in out.iterdir()}
    assert {"Structure_Preview.docx", "report.html", "checks.json"} <= names
    assert len([n for n in names if n.startswith("Sample_pages_")]) == 3
    assert "NOT_READY.txt" not in names
    checks = json.loads((out / "checks.json").read_text())["Structure preview"]
    ids = {c["id"] for c in checks}
    # every check appears — itself, or through its sub-checks (6.5 → 6.5.1 …)
    missing = [
        cid
        for cid, _, _ in checker.CATALOG
        if cid not in ids and not any(i.startswith(cid + ".") for i in ids)
    ]
    assert not missing
    gate = [c for c in checks if c["gate"]]
    assert gate and all(c["status"] == "passed" for c in gate)
    not_run = [c for c in checks if c["status"] == "not run"]
    assert all(c["detail"] for c in not_run)  # always says why
    html = (out / "report.html").read_text()
    assert "Ready to send" in html and "Structure_Preview.docx" in html
    # the report leads with the overview, then the findings, then the checks
    order = ["Overview", "Recommendations", "Tests", "The findings in detail", "Checks —"]
    positions = [html.index(s) for s in order]
    assert positions == sorted(positions)


def test_body_choice() -> None:
    layout = load_profile()
    assert _body_choice("b", layout) == (10.5, 14.0)
    assert _body_choice("11/15", layout) == (11.0, 15.0)
    with pytest.raises(click.BadParameter):
        _body_choice("Z", layout)


def test_format_command(manuscript: Path, tmp_path: Path) -> None:
    run = CliRunner()
    book = tmp_path / "book"
    assert run.invoke(cli, ["init", str(manuscript), "--book", str(book)]).exit_code == 0
    for line, kind in ANSWERS.items():
        assert run.invoke(cli, ["answer", "--book", str(book), line, kind]).exit_code == 0
    # One delivery (2026-11-30): format runs without an approval gate; the
    # body text falls back to the profile's proposal (10.5 / 14)
    assert run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"]).exit_code == 0
    bad = run.invoke(cli, ["approve", "--book", str(book), "round-009", "--by", "X"])
    assert bad.exit_code != 0  # not a delivery
    res = run.invoke(cli, ["format", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    out = book / "rounds" / "round-002"
    names = {p.name for p in out.iterdir()}
    # e-book + paperback (2026-12-05): both versions, named after their kind
    assert {
        "Ebook_Formatted.docx",
        "Paperback_Formatted.docx",
        "settings.yml",
        "layout.yml",
        "TOOL_VERSION.txt",
        "round.json",
        "overview.json",
    } <= names
    assert "Hardcover_Formatted.docx" not in names
    assert "NOT_READY.txt" not in names
    info = json.loads((out / "round.json").read_text())
    assert info["delivery"] == 2 and info["gate"]
    checks = json.loads((out / "checks.json").read_text())
    assert set(checks) == {"E-book", "Paperback"}
    for name, rs in checks.items():
        assert all(c["status"] == "passed" for c in rs if c["gate"]), name
    by_id = {c["id"]: c for c in checks["E-book"]}
    for cid in ("13.1", "13.2", "13.3", "13.4", "13.8", "13.9", "4.6", "5.1", "8.3"):
        assert by_id[cid]["status"] == "passed", (cid, by_id[cid]["detail"])
    overview = json.loads((out / "overview.json").read_text())
    assert overview["ready"] and len(overview["tests"]) == 5
    assert all(not g["failed"] for g in overview["tests"])
    ebook = Document(str(out / "Ebook_Formatted.docx"))
    assert ebook.styles["Normal"].font.size.pt == 10.5
    assert ebook.core_properties.identifier.endswith("|round-002|ebook")
    # the e-book carries no page numbers (2026-12-05); the paperback is the
    # same book with mirrored pages and the centred page-number footer
    assert "mirrorMargins" not in ebook.settings.element.xml
    assert ebook.sections[-1].footer.is_linked_to_previous
    paper = Document(str(out / "Paperback_Formatted.docx"))
    assert "mirrorMargins" in paper.settings.element.xml
    assert "embedTrueTypeFonts" in paper.settings.element.xml
    assert paper.core_properties.identifier.endswith("|round-002|paperback")
    psec = paper.sections[-1]
    assert not psec.footer.is_linked_to_previous
    assert "PAGE" in psec.footer.part.element.xml
    from docx.shared import Cm as _Cm

    assert abs(psec.left_margin - _Cm(1.40)) < 3600
    assert abs(psec.right_margin - _Cm(1.15)) < 3600
    # breaks survive only inside list items (the text stays under its bullet)
    for br in ebook.element.body.iter(qn("w:br")):
        if br.get(qn("w:type")) in (None, "textWrapping"):
            p = next(a for a in br.iterancestors() if a.tag == qn("w:p"))
            assert p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is not None
    # the e-book's contents carry no page numbers (2026-12-05) — titles and
    # links only; the paperback keeps the numbered slots
    toc_ps = [p for p in ebook.paragraphs if p.style.name.lower() in ("toc 1", "toc 2")]
    assert toc_ps and all("\t" not in p.text for p in toc_ps)
    ptoc = [p for p in paper.paragraphs if p.style.name.lower() in ("toc 1", "toc 2")]
    assert ptoc and all("\t" in p.text for p in ptoc)
    # the space after a symbol that starts a new line stays (0.5)
    assert any(p.text == " die erste Art mit Pfeil davor." for p in ebook.paragraphs) or any(
        p.text.endswith(" die erste Art mit Pfeil davor.") for p in ebook.paragraphs
    )


def test_reproducible_ignores_how_empty_text_is_written(formatted, tmp_path: Path) -> None:
    import shutil

    _, out, _, _, _ = formatted
    resaved = tmp_path / "resaved.docx"
    shutil.copy2(out, resaved)
    Document(str(resaved)).save(str(resaved))  # what tagging a delivered file does
    assert checks_more.check_reproducible(out, resaved).status == checker.PASSED


def test_all_profiles_load() -> None:
    from book_susanne.project import load_profile

    for name in ("default_profile", "susanne_pe_profile", "sk_romans_profile", "default"):
        layout = load_profile(name)
        assert layout["font"] == "Source Sans Pro"
        assert layout["quote"]["attribution_max_chars"] == 160
        assert layout["front"]["imprint_size_pt"] == 9


def test_formatting_twice_is_idempotent(manuscript: Path, tmp_path: Path) -> None:
    """Feeding the formatted book back into the formatter changes nothing
    (asked 2026-11-30): generated artefacts are disposable and every rule
    re-applies to its own output."""
    layout = load_profile()
    for mode in ("print", "ebook"):
        st1 = structure.detect(docxread.read(manuscript), layout["labels"]["de"], ANSWERS)
        out1 = tmp_path / f"{mode}1.docx"
        formatter.format_book(manuscript, out1, st1, layout, mode)
        st2 = structure.detect(docxread.read(out1), layout["labels"]["de"], ANSWERS)
        out2 = tmp_path / f"{mode}2.docx"
        formatter.format_book(out1, out2, st2, layout, mode)
        r = checks_more.check_reproducible(out1, out2)
        assert r.status == checker.PASSED, (mode, r.detail)


def test_list_spacing_rules(manuscript: Path, tmp_path: Path) -> None:
    from docx.shared import Cm as DocxCm

    doc = Document(str(manuscript))
    # a simple list whose last item carries a stray hanging indent (as the
    # real manuscript does) stays a simple list at line distance
    for t in ("Kurz eins", "Kurz zwei", "Kurz drei"):
        q = doc.add_paragraph(t, style="List Bullet")
    q.paragraph_format.left_indent = DocxCm(1.25)
    doc.add_paragraph("Ein Absatz dazwischen.")
    # a list of long items (each wraps over lines) reads as loose paragraphs
    for t in ("Lang eins: " + "viel Text " * 15, "Lang zwei: " + "viel Text " * 15):
        doc.add_paragraph(t, style="List Bullet")
    doc.add_paragraph("Und noch ein Absatz.")
    src = tmp_path / "lists.docx"
    doc.save(src)
    layout = load_profile()
    st = structure.detect(docxread.read(src), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "lists-out.docx"
    formatter.format_book(src, out, st, layout, "print")
    d2 = Document(str(out))
    after = {
        p.text[:9]: (
            p.paragraph_format.space_after.pt
            if p.paragraph_format.space_after is not None
            else None
        )
        for p in d2.paragraphs
        if p.text.startswith(("Kurz", "Lang"))
    }
    assert after["Kurz eins"] == 0 and after["Kurz zwei"] == 0  # simple: line distance
    body_after = layout["body"]["after_pt"]
    assert after["Lang eins"] == body_after  # long items: paragraph distance


def test_attribution_binds_after_ebook_split(manuscript: Path, tmp_path: Path) -> None:
    # the author packs quote, attribution and the next body paragraph into ONE
    # paragraph with line breaks (the "Anonymes Zitat" case, 2026-12-02):
    # after the e-book split the attribution must bind to its quote
    doc = Document(str(manuscript))
    q = doc.add_paragraph()
    for text, italic in (
        ("„Ein Zitat über zwei Zeilen und kein", True),
        ("\nEnde mit mehr Worten dahinter.“", True),
        ("\nAnonymes Zitat aus einer Umfrage", True),
        ("\n\nDanach geht der normale Text einfach weiter.", False),
    ):
        r = q.add_run(text)
        r.italic = italic
    src = tmp_path / "quote.docx"
    doc.save(src)
    layout = load_profile()
    st = structure.detect(docxread.read(src), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "quote-out.docx"
    formatter.format_book(src, out, st, layout, "ebook")
    d2 = Document(str(out))
    ps = [p for p in d2.paragraphs]
    attr = next(i for i, p in enumerate(ps) if p.text.startswith("Anonymes Zitat"))
    prev = ps[attr - 1]
    assert prev.text.startswith("Ende mit mehr")
    assert prev.paragraph_format.space_after is not None
    assert prev.paragraph_format.space_after.pt == 0  # bound: no blank above the name
    assert prev.paragraph_format.keep_with_next


def test_lead_ins_are_recognised_and_spaced(manuscript: Path, tmp_path: Path) -> None:
    doc = Document(str(manuscript))
    for t in (
        "Was ist ein Hebel?",
        "Die Vorteile für den Anleger:",
        "Beispiel: Lego-Set",
        "Was wird konkret vorbereitet? Die Firma durchleuchtet sich selbst!",
        "Dieser Satz ist nur betont.",
    ):
        q = doc.add_paragraph()
        q.add_run(t).bold = True
        doc.add_paragraph("Gewone tekst eronder met voldoende woorden om door te lopen.")
    src = tmp_path / "leads.docx"
    doc.save(src)
    layout = load_profile()
    st = structure.detect(
        docxread.read(src), layout["labels"]["de"], ANSWERS, {"numbered_headings_only": True}
    )
    texts = {next(p.text for p in docxread.read(src).paragraphs if p.idx == i) for i in st.lead_ins}
    assert "Was ist ein Hebel?" in texts
    assert "Die Vorteile für den Anleger:" in texts
    assert "Beispiel: Lego-Set" in texts
    assert "Was wird konkret vorbereitet? Die Firma durchleuchtet sich selbst!" in texts
    assert "Dieser Satz ist nur betont." not in texts  # emphasised sentence stays text
    out = tmp_path / "leads-out.docx"
    formatter.format_book(src, out, st, layout, "ebook")
    d2 = Document(str(out))
    hebel = next(p for p in d2.paragraphs if p.text == "Was ist ein Hebel?")
    assert hebel.style.name == "BS Lead-in"
    assert d2.styles["BS Lead-in"].paragraph_format.space_before.pt == 12
    assert d2.styles["BS Lead-in"].paragraph_format.keep_with_next


def test_element_inventory(manuscript: Path, tmp_path: Path) -> None:
    from book_susanne import inventory

    layout = load_profile()
    st = structure.detect(docxread.read(manuscript), layout["labels"]["de"], ANSWERS)
    items = inventory.classify(manuscript, st, layout)
    elements = [i["element"] for i in items]
    for want in ("title-page line", "chapter title", "subchapter title", "caption", "table"):
        assert want in elements, want
    # counts first, then the whole book in order
    html = inventory.render_html(items, layout, "Testbuch", "round 001")
    assert html.index("Counts and settings") < html.index("The whole book, element by element")
    assert "chapter title" in html and "Settings applied" in html


def test_multiline_list_items_get_paragraph_distance(manuscript: Path, tmp_path: Path) -> None:
    doc = Document(str(manuscript))
    els = []
    for t in ("Alpha einfach", "Beta einfach"):
        q = doc.add_paragraph(t, style="List Bullet")
        els.append(q._p)
    els.append(doc.add_paragraph("Ein Absatz zwischen den beiden Listen.")._p)
    for t in ("Gamma Titel", "Delta Titel"):
        q = doc.add_paragraph(t, style="List Bullet")
        q.add_run().add_break()
        q.add_run("mit einer zweiten Zeile darunter.")
        els.append(q._p)
    anchor = next(q for q in doc.paragraphs if q.text == "Wichtig ist dies")
    for e in reversed(els):
        anchor._p.addnext(e)
    src = tmp_path / "m.docx"
    doc.save(str(src))
    layout = load_profile()
    st = structure.detect(docxread.read(src), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "out.docx"
    formatter.format_book(src, out, st, layout, "print")
    ps = Document(str(out)).paragraphs
    alpha = next(p for p in ps if p.text == "Alpha einfach")
    gamma = next(p for p in ps if p.text.startswith("Gamma Titel"))
    # a simple list sits at line distance; multi-line items at paragraph distance
    assert alpha.paragraph_format.space_after.pt == 0
    assert gamma.paragraph_format.space_after.pt == 8
    # and the intro above a multi-line list keeps the paragraph distance too
    between = next(p for p in ps if p.text.startswith("Ein Absatz zwischen"))
    assert between.paragraph_format.space_after is None
