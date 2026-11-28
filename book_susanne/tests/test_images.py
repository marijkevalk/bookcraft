"""Swapping in image files the client delivers (F7): same place and width,
exactly the delivered file, and the checks prove it."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from click.testing import CliRunner
from PIL import Image

from book_susanne import checker, docxread, formatter, structure
from book_susanne.cli import cli
from book_susanne.project import Book, load_profile

ANSWERS = {"Wichtig ist dies": "text", "2.1.1 Dritte Ebene": "subchapter"}


def _png(path: Path, w: int, h: int) -> Path:
    Image.new("RGB", (w, h), (10, 120, 200)).save(path)
    return path


def _book(manuscript: Path, tmp_path: Path) -> Path:
    run = CliRunner()
    book = tmp_path / "book"
    assert run.invoke(cli, ["init", str(manuscript), "--book", str(book)]).exit_code == 0
    for line, kind in ANSWERS.items():
        assert run.invoke(cli, ["answer", "--book", str(book), line, kind]).exit_code == 0
    return book


def _blobs(docx: Path) -> set[str]:
    with zipfile.ZipFile(docx) as z:
        return {
            hashlib.sha256(z.read(n)).hexdigest()
            for n in z.namelist()
            if n.startswith("word/media/")
        }


def test_swap_by_caption_and_preview(manuscript: Path, tmp_path: Path) -> None:
    book = _book(manuscript, tmp_path)
    run = CliRunner()
    better = _png(tmp_path / "better.png", 2400, 1600)  # same shape as the 600 × 400 original
    res = run.invoke(cli, ["swap-image", "--book", str(book), "1.1", str(better)])
    assert res.exit_code == 0, res.output
    assert "image #1 (Abbildung 1.1)" in res.output and "508 dpi" in res.output
    listing = run.invoke(cli, ["images", "--book", str(book)]).output
    assert "swapped" in listing
    res = run.invoke(cli, ["preview", "--book", str(book), "--no-pdf"])
    assert res.exit_code == 0, res.output
    out = book / "rounds" / "round-001"
    assert "NOT_READY.txt" not in {p.name for p in out.iterdir()}
    new_sha = hashlib.sha256(better.read_bytes()).hexdigest()
    assert new_sha in _blobs(out / "Structure_Preview.docx")
    checks = {
        c["id"]: c for c in json.loads((out / "checks.json").read_text())["Structure preview"]
    }
    for cid in ("6.2", "6.3", "6.4"):
        assert checks[cid]["status"] == "passed", (cid, checks[cid])
    assert "#1 " not in " ".join(checks["6.6"]["items"])  # no longer low
    assert "swapped for" in (out / "report.html").read_text()


def test_different_shape_needs_consent(manuscript: Path, tmp_path: Path) -> None:
    book = _book(manuscript, tmp_path)
    run = CliRunner()
    square = _png(tmp_path / "square.png", 1500, 1500)
    res = run.invoke(cli, ["swap-image", "--book", str(book), "#1", str(square)])
    assert res.exit_code != 0 and "different shape" in res.output
    res = run.invoke(cli, ["swap-image", "--book", str(book), "#1", str(square), "--new-shape"])
    assert res.exit_code == 0, res.output
    b = Book(book)
    layout = load_profile()
    st = structure.detect(docxread.read(b.manuscript()), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "out.docx"
    fres = formatter.format_book(b.manuscript(), out, st, layout, "print", swaps=b.swaps())
    ctx = checker.Context("print", layout, swapped_images=fres.swapped)
    results = {r.id: r for r in checker.check_images(b.manuscript(), out, ctx)}
    assert results["6.4"].status == checker.PASSED  # square, shown square: no distortion
    assert results["6.2"].status == checker.PASSED


def test_a_wrong_file_is_caught(manuscript: Path, tmp_path: Path) -> None:
    book = _book(manuscript, tmp_path)
    better = _png(tmp_path / "better.png", 2400, 1600)
    CliRunner().invoke(cli, ["swap-image", "--book", str(book), "#1", str(better)])
    b = Book(book)
    layout = load_profile()
    st = structure.detect(docxread.read(b.manuscript()), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "out.docx"
    fres = formatter.format_book(b.manuscript(), out, st, layout, "print", swaps=b.swaps())
    (orig_sha,) = fres.swapped
    wrong = checker.Context("print", layout, swapped_images={orig_sha: "0" * 64})
    assert {r.id: r for r in checker.check_images(b.manuscript(), out, wrong)}["6.2"].status == (
        checker.FAILED
    )
    unswapped = checker.Context("print", layout)  # a swap nobody asked for
    assert {r.id: r for r in checker.check_images(b.manuscript(), out, unswapped)}[
        "6.2"
    ].status == checker.FAILED
