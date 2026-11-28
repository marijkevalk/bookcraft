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
    assert pdfcheck._tokens("ﬁnden m²") == ["finden", "m", "2"]  # ligature, superscript
    assert pdfcheck._tokens("Fußnote1") == ["Fußnote", "1"]  # a note mark glued to its word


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
    words, starts, _floating = pdfcheck.docx_tokens(approved)
    assert "Inhaltsverzeichnis" in words and "Abbildungsverzeichnis" in words
    assert starts  # the list items
    assert pdfcheck.header_rows(approved)  # header rows that repeat on each page


def _pdf(path: Path, content: bytes, heading_top: float | None = None) -> Path:
    """A one-page 6 x 9 in PDF with a 1-pixel image /Im1, Helvetica /F1 and,
    optionally, a heading bookmark at `heading_top`."""
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        Fit,
        NameObject,
        NumberObject,
    )

    w = PdfWriter()
    page = w.add_blank_page(432, 648)
    img = DecodedStreamObject()
    img.set_data(b"\x00\x00\x00")
    img.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
            NameObject("/BitsPerComponent"): NumberObject(8),
        }
    )
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/XObject"): DictionaryObject({NameObject("/Im1"): w._add_object(img)}),
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)}),
            NameObject("/ProcSet"): ArrayObject([NameObject("/PDF")]),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(content)
    page[NameObject("/Contents")] = w._add_object(stream)
    if heading_top is not None:
        w.add_outline_item(title="1. Kapitel", page_number=0, fit=Fit.xyz(40, heading_top, 0))
    w.write(str(path))
    return path


TEXT = b"BT /F1 10 Tf 60 500 Td (Text) Tj ET "
IMAGE = b"q 200 0 0 100 60 300 cm /Im1 Do Q "


def test_a_clean_page_passes(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "ok.pdf", TEXT + IMAGE, heading_top=560)
    res = {r.id: r for r in pdfcheck.check_page_positions(pdf, load_profile())}
    assert res["12.3"].status == checker.PASSED and res["12.5"].status == checker.PASSED


def test_a_picture_past_the_edge_fails_unless_clipped(tmp_path: Path) -> None:
    wide = b"q 500 0 0 100 -30 300 cm /Im1 Do Q "
    res = {
        r.id: r
        for r in pdfcheck.check_page_positions(_pdf(tmp_path / "a.pdf", wide), load_profile())
    }
    assert res["12.5"].status == checker.FAILED
    clipped = b"q 60 300 200 100 re W n " + wide + b"Q "
    res = {
        r.id: r
        for r in pdfcheck.check_page_positions(_pdf(tmp_path / "b.pdf", clipped), load_profile())
    }
    assert res["12.5"].status == checker.PASSED


def test_text_on_a_picture_fails(tmp_path: Path) -> None:
    on_top = IMAGE + b"BT /F1 10 Tf 100 350 Td (oops) Tj ET "
    res = {
        r.id: r
        for r in pdfcheck.check_page_positions(_pdf(tmp_path / "c.pdf", on_top), load_profile())
    }
    assert res["12.5"].status == checker.FAILED and "on a picture" in res["12.5"].items[0]


def test_a_heading_at_the_bottom_fails(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "d.pdf", TEXT, heading_top=60)
    res = {r.id: r for r in pdfcheck.check_page_positions(pdf, load_profile())}
    assert res["12.3"].status == checker.FAILED and "bottom of page 1" in res["12.3"].items[0]


def test_widow_control_is_read_from_the_book_file(manuscript: Path, tmp_path: Path) -> None:
    formatted = _formatted(manuscript, tmp_path)
    pdf = _pdf(tmp_path / "e.pdf", TEXT, heading_top=560)
    res = {r.id: r for r in pdfcheck.check_page_positions(pdf, load_profile(), formatted)}
    assert res["12.3"].status == checker.PASSED and "widow" in res["12.3"].detail
    res = {r.id: r for r in pdfcheck.check_page_positions(pdf, load_profile(), manuscript)}
    assert res["12.3"].status == checker.FAILED  # the raw manuscript doesn't switch it on


def test_footnotes_and_text_boxes_float() -> None:
    note = pdfcheck.NOTE + "1"
    a = ["Ein", "Satz", "mit", "Fußnote", note, "und", "mehr", "Text"]
    floating = [["1", "Eine", "Quelle", "2025"], ["Kasten"]]
    # the mark in the text, the note at the bottom of the page, the box elsewhere
    b = ["Kasten", "Ein", "Satz", "mit", "Fußnote", "1", "und", "mehr", "Text", "1", "Eine"]
    b += ["Quelle", "2025"]
    assert pdfcheck.compare(a, set(), b, [], floating) == []
    lost = pdfcheck.compare(a, set(), b[:-3], [], floating)  # the note's text is missing
    assert lost and "not found" in lost[-1]
    no_mark = [x for k, x in enumerate(b) if k != 5]
    assert pdfcheck.compare(a, set(), no_mark, [], floating)


def test_book_file_notes_and_boxes(manuscript: Path, tmp_path: Path) -> None:
    formatted = _formatted(manuscript, tmp_path)
    words, _starts, floating = pdfcheck.docx_tokens(formatted)
    assert pdfcheck.NOTE + "1" in words
    assert ["1", "Eine", "Fußnote", "mit", "Quelle", "2025"] in floating
    assert ["Kasten"] in floating and "Kasten" not in words


def test_equations_are_read_and_page_numbers_dropped(manuscript: Path, tmp_path: Path) -> None:
    words, _starts, _floating = pdfcheck.docx_tokens(_formatted(manuscript, tmp_path))
    k = words.index("Formel")
    assert words[k + 1 : k + 4] == ["a", "b", "c"]  # the equation a+b=c
    # the footer's number, even when a text box is listed after it
    assert pdfcheck._without_page_number("ein Absatz\n6\nKasten", 6) == "ein Absatz Kasten"
    assert pdfcheck._without_page_number("Seite zu Ende\n12", 12) == "Seite zu Ende"
    assert pdfcheck._without_page_number("Version 1.6 am Ende", 6) == "Version 1.6 am Ende"
