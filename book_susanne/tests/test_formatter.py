"""The formatter (step 3): the formatted made-up manuscript passes every check
that runs without LibreOffice, and the layout is what the PRD agreed."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from click.testing import CliRunner
from docx import Document
from docx.oxml.ns import qn

from book_susanne import checker, checks_more, docxread, formatter, samples, structure
from book_susanne.cli import cli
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


def test_one_page_number_per_footer(formatted) -> None:
    _, out, _, _, _ = formatted
    doc = Document(str(out))
    main = doc.sections[-1]
    for footer in (main.footer, main.even_page_footer):
        instr = [i.text for i in footer._element.iter(qn("w:instrText"))]
        assert [i.split()[0] for i in instr if i and i.split()] == ["PAGE"]
        assert footer._element.find(qn("w:sdt")) is None  # Word's own block is gone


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
    first = run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"])
    assert first.exit_code != 0 and "answer them first" in first.output
    assert not (book / "rounds").exists() or not any((book / "rounds").iterdir())
    for line, kind in ANSWERS.items():
        assert run.invoke(cli, ["answer", "--book", str(book), line, kind]).exit_code == 0
    res = run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    out = book / "rounds" / "round-001"
    names = {p.name for p in out.iterdir()}
    assert {"Structure_Preview.docx", "report.html", "checks.json"} <= names
    assert len([n for n in names if n.startswith("Sample_pages_")]) == 3
    assert "NOT_READY.txt" not in names
    checks = json.loads((out / "checks.json").read_text())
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
