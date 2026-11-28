"""Print PDFs (F11) without LibreOffice: the word comparison that proves a PDF
says what the book file says, and the contents renumbering. The LibreOffice
export itself is proven by the deploy smoke test on the server."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from book_susanne import checker, docxread, formatter, pdfcheck, printpdf, structure
from book_susanne.project import load_profile

ANSWERS = {"Wichtig ist dies": "text", "2.1.1 Dritte Ebene": "subchapter"}


def test_tokens_ignore_hyphenation() -> None:
    assert pdfcheck._tokens("Unter-\nnehmen") == pdfcheck._tokens("Unternehmen")
    assert pdfcheck._tokens("Private-\nEquity-Firmen") == pdfcheck._tokens("Private-Equity-Firmen")
    assert pdfcheck._tokens("ﬁnden m²") == ["finden", "m2"]  # ligature, superscript


def test_same_words_pass() -> None:
    a = ["Ein", "Satz", "mit", "12", "Wörtern"]
    assert pdfcheck.compare(a, set(), list(a)) == []


def test_a_missing_word_fails() -> None:
    a = ["Ein", "Satz", "mit", "vielen", "Wörtern", "und", "mehr"]
    b = ["Ein", "Satz", "mit", "Wörtern", "und", "mehr"]
    assert pdfcheck.compare(a, set(), b)


def test_a_changed_number_fails() -> None:
    # the kind of error LibreOffice made with \\s: "Abbildung 4.1" shown as 4.10
    a = ["Abbildung", "4", "1", "Die", "Phasen"]
    b = ["Abbildung", "4", "10", "Die", "Phasen"]
    assert pdfcheck.compare(a, set(), b)


def test_list_labels_only_where_a_list_starts() -> None:
    a = ["Schritte", "Erstens", "gut", "Zweitens", "besser"]
    b = ["Schritte", "1", "Erstens", "gut", "2", "Zweitens", "besser"]
    assert pdfcheck.compare(a, {1, 3}, b) == []
    assert pdfcheck.compare(a, {1}, b)  # "2" where no list item starts


def test_split_words_and_repeated_headers() -> None:
    a = ["für", "Informationszwecken", "Jahr", "Wert", "2020", "10", "2021", "12"]
    b = ["für", "Infor", "mationszwecken", "Jahr", "Wert", "2020", "10", "Jahr", "Wert"]
    b += ["2021", "12"]
    assert pdfcheck.compare(a, set(), b, [["Jahr", "Wert"]]) == []
    assert pdfcheck.compare(a, set(), b)  # the repeat is only fine for a header row


def _formatted(manuscript: Path, tmp_path: Path) -> Path:
    layout = load_profile()
    st = structure.detect(docxread.read(manuscript), layout["labels"]["de"], ANSWERS)
    out = tmp_path / "Paperback_Formatted.docx"
    formatter.format_book(manuscript, out, st, layout, "print")
    return out


def test_entries_and_renumbering(manuscript: Path, tmp_path: Path) -> None:
    approved = _formatted(manuscript, tmp_path)
    copy = tmp_path / "copy.docx"
    shutil.copy2(approved, copy)
    entries = printpdf._entries(copy)
    assert [t for _, t, _ in entries.toc_entries][:2] == ["1. Einleitung", "1.1 Erster Teil"]
    assert entries.figure_entries and entries.list_titles
    pages = {mark: 40 + n for n, (_, _, mark) in enumerate(entries.toc_entries)}
    changed = printpdf.set_page_numbers(copy, pages)
    assert changed == len(pages)
    assert printpdf.set_page_numbers(copy, pages) == 0  # stable
    numbers = [n for _, n in pdfcheck.toc_numbers(copy)]
    assert numbers == [40 + n for n in range(len(pages))]
    same = printpdf.same_but_numbers(approved, copy, changed)
    assert same.status == checker.PASSED and same.gate
    # anything else changed in the source is caught
    with zipfile.ZipFile(copy) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    edited = tmp_path / "edited.docx"
    with zipfile.ZipFile(edited, "w") as z:
        for i, data in items:
            if i.filename == "word/document.xml":
                data = data.replace(b"Erster Teil", b"Erste Teil", 1)
            z.writestr(i, data)
    assert printpdf.same_but_numbers(approved, edited, changed).status == checker.FAILED


def test_book_words_include_generated_contents(manuscript: Path, tmp_path: Path) -> None:
    approved = _formatted(manuscript, tmp_path)
    words, starts = pdfcheck.docx_tokens(approved)
    assert "Inhaltsverzeichnis" in words and "Abbildungsverzeichnis" in words
    assert starts  # the list items
    assert pdfcheck.header_rows(approved)  # header rows that repeat on each page
