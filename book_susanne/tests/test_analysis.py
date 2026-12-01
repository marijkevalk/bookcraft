"""The analysis step (PRD F3/F4) on the made-up manuscript."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from docx import Document
from docx.shared import Pt

from book_susanne import docxread, structure
from book_susanne.analysis import analyse, kdp_margin
from book_susanne.project import load_profile


def run(manuscript: Path, answers: dict[str, str] | None = None) -> tuple[Any, Any, dict[str, Any]]:
    layout = load_profile()
    doc = docxread.read(manuscript)
    st = structure.detect(doc, layout["labels"]["de"], answers or {})
    return doc, st, analyse(doc, st, layout, manuscript)


def heading(st: structure.Structure, text: str) -> structure.Heading:
    return next(h for h in st.headings if h.text == text)


def test_body_size_is_the_running_text(manuscript: Path) -> None:
    _, st, _ = run(manuscript)
    assert st.body_size == 11


def test_title_page_and_typed_toc_are_not_headings(manuscript: Path) -> None:
    _, st, _ = run(manuscript)
    assert len(st.title_lines) == 2
    assert len(st.toc_entries) == 5
    # the typed list's "1. Einleitung" is not the chapter; the real one comes later
    assert sum(1 for h in st.headings if h.text == "1. Einleitung") == 1
    assert heading(st, "1. Einleitung").idx > max(st.toc_entries)


def test_numbered_only_doubts_body_parts_not_front_titles(manuscript: Path) -> None:
    layout = load_profile()
    doc = docxread.read(manuscript)
    st = structure.detect(doc, layout["labels"]["de"], {}, {"numbered_headings_only": True})
    for h in st.headings:
        if h.kind == "part" and (st.first_chapter is None or h.idx < st.first_chapter):
            assert h.how != "uncertain", f"front title doubted: {h.text}"
    # "Glossar" is not in the typed table of contents, so in the body it is a pick
    glossar = next(h for h in st.headings if h.text == "Glossar")
    assert glossar.how == "uncertain"


def test_toc_listed_end_part_is_certain(tmp_path: Path) -> None:
    doc = Document()
    for text, size, bold in (
        ("Inhaltsverzeichnis", 14, True),
        ("1. Einleitung", 12, True),
        ("Danksagung", 12, True),
        ("1. Einleitung", 18, True),
        ("Lauftext. " * 20, 11, False),
        ("Danksagung", 18, True),
        ("Danke an alle.", 11, False),
    ):
        para = doc.add_paragraph()
        run = para.add_run(text.strip())
        run.bold, run.font.size = bold, Pt(size)
    path = tmp_path / "mini.docx"
    doc.save(path)
    layout = load_profile()
    st = structure.detect(
        docxread.read(path), layout["labels"]["de"], {}, {"numbered_headings_only": True}
    )
    thanks = next(h for h in st.headings if h.text == "Danksagung")
    assert thanks.kind == "part" and thanks.how == "rule"
    assert "typed table of contents" in thanks.reason


def test_chapters_subchapters_and_parts_by_rule(manuscript: Path) -> None:
    _, st, _ = run(manuscript)
    assert heading(st, "1. Einleitung").kind == "chapter"
    assert heading(st, "1. Einleitung").how == "rule"
    assert heading(st, "2. Grundlagen").kind == "chapter"  # 20 pt, still a chapter
    assert heading(st, "1.1 Erster Teil").kind == "subchapter"
    assert heading(st, "Ein Zwischentitel").kind == "subheading"
    assert heading(st, "Ein Zwischentitel").how == "rule"
    assert heading(st, "Glossar").kind == "part"
    assert heading(st, "Widmung").kind == "part"


def test_doubtful_lines_are_asked_not_guessed(manuscript: Path) -> None:
    _, st, _ = run(manuscript)
    asked = {h.text for h in st.uncertain}
    assert asked == {"Wichtig ist dies"}
    assert all(h.reason for h in st.uncertain)


def test_answers_are_used_and_survive_by_text(manuscript: Path) -> None:
    _, st, _ = run(manuscript, {"Wichtig ist dies": "text", "2.1.1 Dritte Ebene": "subchapter"})
    assert not st.uncertain
    assert all(h.text != "Wichtig ist dies" for h in st.headings)
    third = heading(st, "2.1.1 Dritte Ebene")
    assert (third.kind, third.how) == ("subchapter", "answered")


def test_heading_text_is_never_changed(manuscript: Path) -> None:
    doc, st, _ = run(manuscript)
    text = {p.idx: structure.norm(p.text) for p in doc.paragraphs}
    assert all(h.text == text[h.idx] for h in st.headings)


def test_captions_source_lines_and_images(manuscript: Path) -> None:
    _, st, a = run(manuscript)
    assert [c.number for c in st.captions] == ["1.1", "1.2", None]
    assert len(st.source_lines) == 1
    low, wide = a["images"][:2]
    assert low["caption"] == "Abbildung 1.1"
    assert low["status"] == "low"
    assert low["dpi"] == pytest.approx(127, abs=2)
    assert "1418 px" in low["advice"]  # 300 dpi at its 12.0 cm print width
    assert wide["wider_than_text"] and wide["caption"] is None
    assert wide["final_cm"][0] == pytest.approx(12.69, abs=0.01)
    nocap = a["prepare"]["figures_without_caption"]
    assert len(nocap) == 3  # the wide image and the two small ones inside running text
    assert "2.1 Zweiter Teil" in nocap[1]["where"]


def test_tables_titles_figure_captions_and_lists(manuscript: Path) -> None:
    _, _, a = run(manuscript)
    p = a["prepare"]
    assert a["counts"]["tables"] == 3
    assert p["tables_without_caption"] == 1  # the first table
    assert p["tables_captioned_as_figures"] == 1  # "Abbildung 1.2" under a table
    assert p["reference_tables"] == 1  # the glossary
    assert a["tables"][0]["rows"] == 3 and a["tables"][0]["cols"] == 2
    assert a["tables"][1]["caption"] == "Abbildung 1.2" and a["tables"][1]["caption_is_figure"]
    assert a["tables"][2]["reference_list"]


def test_one_caption_for_several_images_without_number(manuscript: Path) -> None:
    _, _, a = run(manuscript)
    parts = a["images"][2:4]
    assert [i["caption"] for i in parts] == ["Abbildung (no number)"] * 2
    assert a["prepare"]["captions_without_number"] == [
        "Abbildung (no number): Zwei Teile, keine Nummer"
    ]


def test_prepare_first_findings(manuscript: Path) -> None:
    _, _, a = run(manuscript)
    p = a["prepare"]
    assert p["empty_paragraphs"] >= 1
    assert (
        p["line_breaks"]["count"] == 5
    )  # outside captions: 1 + list item + symbol + 2 before the dot
    assert p["language_tags"]["other"] == {"tr-TR": 1}


def test_typed_toc_compared_with_headings(manuscript: Path) -> None:
    _, _, a = run(manuscript)
    t = a["typed_toc"]
    assert t["present"] and t["entries"] == 5
    assert t["same"] == 3
    assert t["wording_differs"] == [
        {"typed": "2.1 Zweiter Teil veraltet", "heading": "2.1 Zweiter Teil"}
    ]
    assert t["no_heading_found"] == ["Ein Kapitel das es nicht gibt"]
    assert "Glossar" in t["heading_not_listed"]


def test_chapter_size_inconsistency_reported(manuscript: Path) -> None:
    _, _, a = run(manuscript)
    chapters = next(i for i in a["inconsistencies"] if i["element"] == "Chapter titles")
    assert {v["look"]["size"] for v in chapters["variants"]} == {18.0, 20.0}


def test_page_estimate_and_kdp_margin(manuscript: Path) -> None:
    _, _, a = run(manuscript)
    pg = a["pages"]
    assert pg["pages"] % 2 == 0 and pg["low"] <= pg["pages"] <= pg["high"]
    layout = load_profile()
    assert kdp_margin(120, layout)["ok"] is True
    assert kdp_margin(320, layout) == {
        "pages": 320,
        "minimum_cm": 1.59,
        "inside_cm": 1.4,
        "ok": False,
    }


def test_the_manuscript_is_only_read(manuscript: Path) -> None:
    before = manuscript.read_bytes()
    run(manuscript)
    assert manuscript.read_bytes() == before


def test_caption_rules(tmp_path: Path) -> None:
    labels = load_profile()["labels"]["de"]
    rx = structure.caption_regex(labels)["figure"]
    assert rx.match("Abbildung 3.1: Ein Bild")
    assert rx.match("Abbildung: Fragebogen ohne Nummer")
    long_caption = "Abbildung 3.8: " + "Unternehmen " * 30 + "\nQuelle: Statistik"
    assert rx.match(structure.norm(long_caption))
    # a sentence that merely starts with the label is not a caption
    assert not rx.match("Abbildung 3.1 zeigt, dass alles gut ist.")
