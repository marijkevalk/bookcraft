"""Manual changes carried over (F13): an edited delivery is compared with what
the tool delivered, every change is listed, text changes reach all three files."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner
from docx import Document
from docx.shared import Pt

from book_susanne import manual
from book_susanne.cli import cli

ANSWERS = {"Wichtig ist dies": "text", "2.1.1 Dritte Ebene": "subchapter"}


def _delivered(manuscript: Path, tmp_path: Path) -> Path:
    run = CliRunner()
    book = tmp_path / "book"
    assert run.invoke(cli, ["init", str(manuscript), "--book", str(book)]).exit_code == 0
    for line, kind in ANSWERS.items():
        assert run.invoke(cli, ["answer", "--book", str(book), line, kind]).exit_code == 0
    assert run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"]).exit_code == 0
    args = ["approve", "--book", str(book), "round-001", "--by", "Client", "--body", "B"]
    assert run.invoke(cli, args).exit_code == 0
    assert run.invoke(cli, ["format", "--book", str(book), "--no-pdf"]).exit_code == 0
    return book


def _edit(delivered: Path, out: Path) -> Path:
    doc = Document(str(delivered))
    ps = doc.paragraphs
    dedication = next(p for p in ps if p.text == "Für alle Tester.")
    for r in dedication.runs:
        r.text = r.text.replace("Tester", "Testerinnen")
    arrow = next(p for p in ps if p.text.startswith("Pfeil"))
    for r in arrow.runs:
        r.font.size = Pt(14)  # a layout change by hand
    dedication.insert_paragraph_before("Ein ganz neuer Absatz von Hand.")
    doc.save(str(out))
    return out


def test_changes_found_and_carried(manuscript: Path, tmp_path: Path) -> None:
    book = _delivered(manuscript, tmp_path)
    delivered = book / "rounds" / "round-002" / "Paperback_Formatted.docx"
    assert manual.read_tag(delivered) == ("book", "round-002", "paperback")
    edited = _edit(delivered, tmp_path / "Paperback_Formatted_edited.docx")
    run = CliRunner()
    res = run.invoke(cli, ["upload", "--book", str(book), str(edited)])
    assert res.exit_code == 0, res.output
    out = res.output
    assert "“Tester.” → “Testerinnen.”" in out and "carried over" in out
    assert "paragraph added" in out and "size" in out
    assert "1 of 3 change(s) carried into manuscript version v002-" in out
    assert "2 need you" in out
    new_ms = sorted((book / "original").glob("v002-*.docx"))[0]
    assert any(p.text == "Für alle Testerinnen." for p in Document(str(new_ms)).paragraphs)

    # the next delivery has the change in all three files, and says so
    res = run.invoke(cli, ["format", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    rnd = book / "rounds" / "round-003"
    for name in ("Paperback_Formatted.docx", "Hardcover_Formatted.docx", "Ebook_Formatted.docx"):
        assert any(p.text == "Für alle Testerinnen." for p in Document(str(rnd / name)).paragraphs)
    checks = json.loads((rnd / "checks.json").read_text())
    by_id = {c["id"]: c for c in checks["Paperback"]}
    for cid in ("16.1", "16.2", "16.3", "16.4"):
        assert by_id[cid]["status"] == "passed", (cid, by_id[cid])
    assert by_id["16.5"]["status"] == "failed"  # two changes wait for a decision
    assert all(c["status"] == "passed" for rs in checks.values() for c in rs if c["gate"])
    assert "Manual changes" in (rnd / "report.html").read_text()


def test_untagged_upload_is_a_new_version(manuscript: Path, tmp_path: Path) -> None:
    book = _delivered(manuscript, tmp_path)
    res = CliRunner().invoke(cli, ["upload", "--book", str(book), str(manuscript)])
    assert res.exit_code == 0 and "no tag" in res.output
    assert sorted((book / "original").glob("v002-*.docx"))


def test_a_file_from_another_book_is_refused(manuscript: Path, tmp_path: Path) -> None:
    book = _delivered(manuscript, tmp_path)
    delivered = book / "rounds" / "round-002" / "Ebook_Formatted.docx"
    doc = Document(str(delivered))
    doc.core_properties.identifier = "book-susanne|other-book|round-002|ebook"
    other = tmp_path / "other.docx"
    doc.save(str(other))
    res = CliRunner().invoke(cli, ["upload", "--book", str(book), str(other)])
    assert res.exit_code != 0 and "other-book" in res.output


def test_layout_changes_become_answers_and_settings(manuscript: Path, tmp_path: Path) -> None:
    import yaml

    book = _delivered(manuscript, tmp_path)
    delivered = book / "rounds" / "round-002" / "Paperback_Formatted.docx"
    doc = Document(str(delivered))
    ps = doc.paragraphs
    italic = next(p for p in ps if p.text.startswith("Ein Satz mit kursivem"))
    italic.style = doc.styles["Heading 2"]  # made a heading in Word
    arrow = next(p for p in ps if p.text.startswith("Pfeil"))
    for r in arrow.runs:
        r.font.size = Pt(14)
    caption = next(p for p in ps if p.text.startswith("Abbildung 1.1"))
    for r in caption.runs:
        r.font.size = Pt(10)
    edited = tmp_path / "edited.docx"
    doc.save(str(edited))
    run = CliRunner()
    res = run.invoke(cli, ["upload", "--book", str(book), str(edited)])
    assert res.exit_code == 0, res.output
    assert "now a subchapter" in res.output and "keep-layout" in res.output
    settings = yaml.safe_load((book / "settings.yml").read_text())
    assert settings["answers"]["headings"]["Ein Satz mit kursivem Wort und m2."] == "subchapter"
    ids = {c["what"].split("”")[0][1:]: c["id"] for c in settings["manual_changes"][-1]["changes"]}
    arrow_id = next(v for k, v in ids.items() if k.startswith("Pfeil"))
    caption_id = next(v for k, v in ids.items() if k.startswith("Abbildung 1.1"))

    res = run.invoke(cli, ["keep-layout", "--book", str(book), arrow_id, "here"])
    assert res.exit_code == 0 and "kept for this paragraph" in res.output
    res = run.invoke(cli, ["keep-layout", "--book", str(book), caption_id, "kind"])
    assert res.exit_code == 0 and "caption" in res.output, res.output
    settings = yaml.safe_load((book / "settings.yml").read_text())
    assert settings["overrides"]["caption"]["size_pt"] == 10.0
    assert run.invoke(cli, ["drop-layout", "--book", str(book), arrow_id]).exit_code != 0  # decided

    res = run.invoke(cli, ["format", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    rnd = book / "rounds" / "round-003"
    out = Document(str(rnd / "Paperback_Formatted.docx"))
    arrow_out = next(p for p in out.paragraphs if p.text.startswith("Pfeil"))
    assert all(r.font.size == Pt(14) for r in arrow_out.runs if r.text.strip())
    heading = next(
        p
        for p in out.paragraphs
        if p.text.startswith("Ein Satz mit kursivem") and not p.style.name.startswith("toc")
    )
    assert heading.style.name == "Heading 2"
    assert out.styles["Caption"].font.size == Pt(10)
    checks = {c["id"]: c for c in json.loads((rnd / "checks.json").read_text())["Paperback"]}
    assert checks["11.7"]["status"] == "passed"  # the kept size is not leftover formatting
    assert checks["16.5"]["status"] == "passed", checks["16.5"]


def test_a_dropped_layout_change_is_not_open(manuscript: Path, tmp_path: Path) -> None:
    book = _delivered(manuscript, tmp_path)
    delivered = book / "rounds" / "round-002" / "Paperback_Formatted.docx"
    doc = Document(str(delivered))
    arrow = next(p for p in doc.paragraphs if p.text.startswith("Pfeil"))
    arrow.alignment = 1  # centred by hand
    edited = tmp_path / "edited.docx"
    doc.save(str(edited))
    run = CliRunner()
    assert run.invoke(cli, ["upload", "--book", str(book), str(edited)]).exit_code == 0
    assert run.invoke(cli, ["drop-layout", "--book", str(book), "L1"]).exit_code == 0
    res = run.invoke(cli, ["format", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    checks = json.loads((book / "rounds" / "round-003" / "checks.json").read_text())
    assert {c["id"]: c for c in checks["Paperback"]}["16.5"]["status"] == "passed"
