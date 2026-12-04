"""The book project and the command line, end to end (PRD F1, F10, O3, 14.1)."""

from __future__ import annotations

import json
import os
import shutil
import stat
from pathlib import Path

import pytest
from click.testing import CliRunner

from book_susanne import cli as cli_mod
from book_susanne.cli import cli
from book_susanne.project import Book, ProjectError

CHROMIUM = any(
    (Path.home() / ".cache" / "ms-playwright").glob("chromium_headless_shell-*")
) or bool(os.environ.get("PLAYWRIGHT_BROWSERS_PATH"))


def _init(tmp_path: Path, manuscript: Path) -> Path:
    book = tmp_path / "book"
    res = CliRunner().invoke(cli, ["init", str(manuscript), "--book", str(book)])
    assert res.exit_code == 0, res.output
    return book


def test_init_copies_the_original_read_only(tmp_path: Path, manuscript: Path) -> None:
    book = Book(_init(tmp_path, manuscript))
    original = book.manuscript()
    assert original.name == "v001-testbuch.docx"
    assert original.read_bytes() == manuscript.read_bytes()
    assert not original.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)
    assert book.settings()["language"] == "de-DE"


def test_tracked_changes_are_accepted_at_init(tmp_path: Path, manuscript: Path) -> None:
    import zipfile

    from lxml import etree

    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    # plant a tracked insertion and deletion in a copy of the fixture
    with zipfile.ZipFile(manuscript) as z:
        items = {i.filename: z.read(i.filename) for i in z.infolist()}
    doc = etree.fromstring(items["word/document.xml"])
    body = doc.find(W + "body")
    p = etree.SubElement(body, W + "p")
    ins = etree.SubElement(p, W + "ins")
    ins.set(W + "id", "1")
    ins.set(W + "author", "t")
    r = etree.SubElement(ins, W + "r")
    t = etree.SubElement(r, W + "t")
    t.text = "Eingefuegter Satz."
    dele = etree.SubElement(p, W + "del")
    dele.set(W + "id", "2")
    dele.set(W + "author", "t")
    r2 = etree.SubElement(dele, W + "r")
    dt = etree.SubElement(r2, W + "delText")
    dt.text = "Geloeschter Satz."
    items["word/document.xml"] = etree.tostring(doc)
    src = tmp_path / "tracked.docx"
    with zipfile.ZipFile(src, "w") as z:
        for name, data in items.items():
            z.writestr(name, data)
    book_dir = _init(tmp_path, src)
    stored = next((book_dir / "original").glob("v001-*.docx"))
    x = zipfile.ZipFile(stored).read("word/document.xml")
    assert b"<w:ins " not in x and b"<w:del " not in x
    assert "Eingefuegter Satz." in x.decode()
    assert "Geloeschter Satz." not in x.decode()
    import json as _json

    versions = _json.loads((book_dir / "original" / "versions.json").read_text())
    assert versions[0].get("accepted_changes", 0) >= 2


def test_analyze_writes_a_new_round_each_time(tmp_path: Path, manuscript: Path) -> None:
    book_dir = _init(tmp_path, manuscript)
    for n in (1, 2):
        res = CliRunner().invoke(cli, ["analyze", "--book", str(book_dir), "--no-pdf"])
        assert res.exit_code == 0, res.output
        out = book_dir / "rounds" / f"round-00{n}"
        data = json.loads((out / "analysis.json").read_text())
        assert data["counts"]["chapters"] == 2
        html = (out / "report.html").read_text()
        assert "Layout analysis" in html
        # The tool's picks for uncertain lines lead the report.
        assert "Decisions the tool made" in html
        assert html.index("Decisions the tool made") < html.index("What was done")


def test_answers_are_saved_and_used(tmp_path: Path, manuscript: Path) -> None:
    book_dir = _init(tmp_path, manuscript)
    runner = CliRunner()
    assert (
        runner.invoke(
            cli, ["answer", "--book", str(book_dir), "Wichtig ist dies", "text"]
        ).exit_code
        == 0
    )
    runner.invoke(cli, ["analyze", "--book", str(book_dir), "--no-pdf"])
    data = json.loads((book_dir / "rounds" / "round-001" / "analysis.json").read_text())
    texts = [h["text"] for h in data["structure"]["uncertain"]]
    # the answered line is settled; x.y.z is a rule now, so only the body-size
    # bold line and the unlisted body part remain picks
    assert "Wichtig ist dies" not in texts and "2.1.1 Dritte Ebene" not in texts


def test_a_changed_original_stops_the_run(tmp_path: Path, manuscript: Path) -> None:
    book_dir = _init(tmp_path, manuscript)
    original = Book(book_dir).manuscript()
    original.chmod(0o644)
    original.write_bytes(original.read_bytes() + b"x")
    res = CliRunner().invoke(cli, ["analyze", "--book", str(book_dir), "--no-pdf"])
    assert res.exit_code != 0 and "has changed" in res.output
    with pytest.raises(ProjectError):
        Book(book_dir).verify_originals()


def test_a_failed_round_is_marked_and_offers_no_report(
    tmp_path: Path, manuscript: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book_dir = _init(tmp_path, manuscript)

    def broken(html: str, path: Path) -> None:
        raise RuntimeError("printer on fire")

    monkeypatch.setattr(cli_mod, "write_pdf", broken)
    res = CliRunner().invoke(cli, ["analyze", "--book", str(book_dir)])
    assert res.exit_code != 0
    out = book_dir / "rounds" / "round-001"
    assert "printer on fire" in (out / "FAILED.txt").read_text()
    assert not (out / "report.pdf").exists() and not (out / "report.html").exists()


def test_a_newer_version_keeps_settings_and_answers(tmp_path: Path, manuscript: Path) -> None:
    book_dir = _init(tmp_path, manuscript)
    runner = CliRunner()
    runner.invoke(cli, ["answer", "--book", str(book_dir), "Wichtig ist dies", "text"])
    newer = tmp_path / "testbuch-v2.docx"
    shutil.copy(manuscript, newer)
    assert runner.invoke(cli, ["add-version", str(newer), "--book", str(book_dir)]).exit_code == 0
    book = Book(book_dir)
    assert [v["file"] for v in book.versions()] == ["v001-testbuch.docx", "v002-testbuch-v2.docx"]
    assert book.manuscript().name == "v002-testbuch-v2.docx"
    assert book.answers() == {"Wichtig ist dies": "text"}


@pytest.mark.skipif(not CHROMIUM, reason="Chromium for Playwright is not installed")
def test_pdf_report(tmp_path: Path, manuscript: Path) -> None:
    book_dir = _init(tmp_path, manuscript)
    res = CliRunner().invoke(cli, ["analyze", "--book", str(book_dir)])
    assert res.exit_code == 0, res.output
    pdf = book_dir / "rounds" / "round-001" / "report.pdf"
    assert pdf.read_bytes()[:5] == b"%PDF-"
