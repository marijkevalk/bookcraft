"""The element inventory (2026-12-01, Marijke): before anything is formatted,
the book as the tool sees it — first the counts per element, then per element
the settings the formatted book will apply, then the whole book as one flat
sequence of elements. Written as its own page next to the analysis report."""

from __future__ import annotations

from collections import Counter
from html import escape
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from book_susanne.formatter import (
    _is_attribution,
    _is_empty,
    _is_italic_para,
    _para_text,
)
from book_susanne.structure import Structure, norm

# display order of the element types (everything else alphabetically after)
ORDER = [
    "title-page line",
    "imprint line",
    "front title",
    "front text",
    "contents title",
    "typed contents line",
    "chapter title",
    "part title",
    "subchapter title",
    "subheading",
    "lead-in",
    "body paragraph",
    "list",
    "quote",
    "letter",
    "quote attribution",
    "figure",
    "caption",
    "caption source line",
    "table",
]

KIND_LABEL = {
    "chapter": "chapter title",
    "part": "part title",
    "subchapter": "subchapter title",
    "subheading": "subheading",
}


def classify(original: Path, st: Structure, layout: dict[str, Any]) -> list[dict[str, str]]:
    """Every block of the manuscript, in order, with the element the tool sees."""
    doc = Document(str(original))
    children = list(doc.element.body.iterchildren())
    heads = {h.idx: h for h in st.headings}
    caps = {c.idx: c for c in st.captions}
    toc = set(st.toc_entries)
    titles = set(st.title_lines)
    sources = set(st.source_lines)
    first = st.first_chapter if st.first_chapter is not None else 0
    attr_max = int(layout.get("quote", {}).get("attribution_max_chars", 120))
    plain = {h.idx: h for h in st.plain}
    lead_idx = set(getattr(st, "lead_ins", []))
    # a letter is an italic block of 4+ lines with its own blank lines — the
    # same rule the formatter's letter pass uses (2026-12-02, Marijke)
    letter_idx: set[int] = set()
    block: list[int] = []
    blanks = 0
    for idx, el in enumerate(children):
        if el.tag == qn("w:p") and _is_empty(el):
            if block:
                blanks += 1
            continue
        if el.tag == qn("w:p") and _is_italic_para(el) and not _is_attribution(el, attr_max):
            block.append(idx)
            continue
        if len(block) >= 4 and blanks:
            letter_idx.update(block)
        block, blanks = [], 0
    if len(block) >= 4 and blanks:
        letter_idx.update(block)
    out: list[dict[str, str]] = []

    def add(element: str, text: str, sure: str = "rule", reason: str = "", key: str = "") -> None:
        out.append(
            {"element": element, "text": text[:90], "sure": sure, "reason": reason, "key": key}
        )

    for idx, el in enumerate(children):
        if el.tag == qn("w:tbl"):
            cell = norm("".join(t.text or "" for t in el.iter(qn("w:t"))))
            add("table", cell)
            continue
        if el.tag != qn("w:p"):
            continue
        text = norm(_para_text(el))
        if idx == st.toc_title:
            add("contents title", text)
            continue
        if idx in toc:
            add("typed contents line", text)
            continue
        if _is_empty(el):
            continue  # blank lines are the tool's job, not the reader's list
        if idx in titles:
            add("title-page line", text)
            continue
        h = heads.get(idx)
        if h is not None:
            add("front title" if idx < first else KIND_LABEL[h.kind], text, h.how, h.reason, h.key)
            continue
        if idx in caps:
            add("caption", text)
            continue
        if idx in sources:
            add("caption source line", text)
            continue
        if el.find(f".//{qn('w:drawing')}") is not None and not text:
            add("figure", "(image)")
            continue
        if idx < first:
            add("imprint line" if text else "front text", text)
            continue
        pr = el.find(qn("w:pPr"))
        ps = pr.find(qn("w:pStyle")) if pr is not None else None
        sid = str(ps.get(qn("w:val"))) if ps is not None else ""
        if (pr is not None and pr.find(qn("w:numPr")) is not None) or sid.startswith("List"):
            add("list item", text)
            continue
        if _is_attribution(el, attr_max):
            add("quote attribution", text, "convention")
            continue
        if _is_italic_para(el):
            add("letter line" if idx in letter_idx else "quote line", text, "convention")
            continue
        if idx in lead_idx:
            add("lead-in", text)
            continue
        hp = plain.get(idx)
        if hp is not None:
            add("body paragraph", text, hp.how, hp.reason, hp.key)
        else:
            add("body paragraph", text)
    # an opsomming, a quote and a letter each count as one element:
    # consecutive lines of the same kind become one entry (2026-12-02)
    group_as = {
        "list item": ("list", "item"),
        "quote line": ("quote", "line"),
        "letter line": ("letter", "line"),
    }
    grouped: list[dict[str, str]] = []
    run_n, run_el = 0, ""
    for it in out:
        g = group_as.get(it["element"])
        if g is not None:
            name, unit = g
            if run_n and run_el == name:
                run_n += 1
                grouped[-1]["reason"] = f"{run_n} {unit}s"
            else:
                run_n, run_el = 1, name
                grouped.append(
                    {
                        "element": name,
                        "text": it["text"],
                        "sure": it["sure"],
                        "reason": f"1 {unit}",
                        "key": "",
                    }
                )
            continue
        run_n, run_el = 0, ""
        grouped.append(it)
    return grouped


def settings_lines(layout: dict[str, Any]) -> dict[str, str]:
    """Per element, the settings the formatted book applies — from the profile."""
    body = layout["body"]
    ch, sub, subh = layout["chapter"], layout["subchapter"], layout["subheading"]
    cap, tab, lst = layout["caption"], layout["table"], layout["list"]
    front = layout.get("front", {})
    toc = layout.get("toc", {})
    quote = layout.get("quote", {})
    return {
        "title-page line": "kept exactly as the manuscript lays it out, blank lines included",
        "imprint line": f"{front.get('imprint_size_pt', 9)} pt, one page together, starts page 2",
        "front title": (
            f"{front.get('title_size_pt', 16)} pt bold, centred, own page, "
            f"{front.get('title_offset_page', 0.25):g} page down"
        ),
        "front text": "kept as the manuscript",
        "contents title": "chapter look; the automatic contents follows it",
        "typed contents line": "removed — replaced by the automatic contents "
        f"(page numbers, no dot leaders, {toc.get('number_gap_cm', 0.75):g} cm gap)",
        "chapter title": (
            f"{ch['size_pt']:g} pt bold, new page, {ch.get('start_offset_page', 0.12):g} "
            "page down (print)"
        ),
        "part title": "as a chapter title; a trailing colon is removed (0.21)",
        "subchapter title": (
            f"{sub['size_pt']:g} pt bold, {sub['before_pt']:g} pt above (exactly — the "
            "paragraph before gives up its space), hanging number indent"
        ),
        "subheading": f"{subh['size_pt']:g} pt bold, {subh['before_pt']:g} pt above (exactly)",
        "lead-in": (
            f"body size, stays bold; {layout.get('lead_in', {}).get('before_pt', 12):g} pt "
            "above, bound to its section; not in the contents"
        ),
        "body paragraph": (
            f"{body['size_pt']:g} pt, {body['line_pt']:g} pt line to line, {body['align']} "
            f"(e-book ragged right), {body['after_pt']:g} pt after; broken sentences rejoin"
        ),
        "list": (
            f"bullet {lst['bullet']}, {lst['indent_cm']:g} cm indent, items at line "
            f"distance (paragraph distance when items run over lines), "
            f"{lst['after_pt']:g} pt after the list; keeps its line breaks"
        ),
        "quote": "body look, emphasis and colour kept; line breaks kept; "
        "its attribution binds directly under it",
        "letter": "keeps the manuscript's exact blank-line rhythm, on one page",
        "quote attribution": (
            f"coloured line (≤ {quote.get('attribution_max_chars', 120)} characters) tight "
            "under its quote, same page"
        ),
        "figure": "centred, at most text width, never enlarged; keeps with its caption",
        "caption": (
            f"{cap['size_pt']:g} pt, label bold, numbered per chapter; "
            f"{cap.get('source_gap_pt', 2):g} pt above its source, "
            f"{cap.get('after_table_pt', 6):g} pt after a table"
        ),
        "caption source line": f"{cap['source_size_pt']:g} pt, part of the image block",
        "table": (
            f"{tab['size_pt']:g} pt, full grid, bold header row, cells vertically centred, "
            "row height from its text, numeric columns right-aligned"
        ),
        "blank line": "removed (the styles space the book) — kept on the title page and "
        "inside letters; removed above headings and page breaks",
    }


def recognition_lines() -> dict[str, str]:
    """Per element, how the tool recognises it — the same wording as the PRD's
    element table, so the inventory explains itself."""
    return {
        "title-page line": "large lines before anything else",
        "imprint line": "front matter after the title page",
        "front title": "unnumbered large bold before the contents",
        "front text": "front matter under a front title",
        "contents title": "the contents word of the book's language",
        "typed contents line": "lines under it that mirror the headings",
        "chapter title": "“N.” + large + bold, or a heading style",
        "part title": "unnumbered large bold after the contents",
        "subchapter title": "“N.N(.N)” + bold or size",
        "subheading": "short bold title-like line (a sentence-like line stays text)",
        "lead-in": "bold one-liner ending in ?, : or nothing (a full stop or ! stays text)",
        "body paragraph": "everything else",
        "list": "consecutive lines with Word numbering or a List style",
        "list follow-up line": "indented line directly after an item",
        "quote": "an all-italic paragraph (or a run of them)",
        "letter": "an italic block of four or more lines with its own blank lines",
        "quote attribution": "short coloured italic line (colour majority)",
        "figure": "a paragraph holding only an image",
        "caption": "label + number (“Abbildung 3.1:”)",
        "caption source line": "“Quelle: …” or smaller text under a caption",
        "table": "a Word table",
        "blank line": "no text and no content",
    }


def render_html(
    items: list[dict[str, str]], layout: dict[str, Any], title: str, round_name: str
) -> str:
    from book_susanne.report import CSS, _e

    counts = Counter(i["element"] for i in items)
    order = [e for e in ORDER if e in counts] + sorted(set(counts) - set(ORDER))
    settings = settings_lines(layout)
    recognised = recognition_lines()
    count_rows = "".join(
        f"<tr><td>{_e(e)}</td><td class='num'>{counts[e]}</td>"
        f"<td class='small'>{_e(recognised.get(e, ''))}</td>"
        f"<td class='small'>{_e(settings.get(e, ''))}</td></tr>"
        for e in order
    )
    sure_tag = {
        "rule": ("rule", "certain"),
        "answered": ("answered", "answered"),
        "uncertain": ("uncertain", "tool's pick"),
        "convention": ("conv", "convention"),
    }

    def tag(i: dict[str, str]) -> str:
        cls, label = sure_tag.get(i.get("sure", "rule"), ("rule", "certain"))
        return f"<span class='tag {cls}'>{label}</span>"

    seq_rows = "".join(
        f"<tr><td class='num'>{n + 1}</td><td>{_e(i['element'])}</td>"
        f"<td>{tag(i)}</td><td class='small'>{_e(i['text'])}</td></tr>"
        for n, i in enumerate(items)
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Element inventory — {escape(title)}</title>
<style>{CSS}.tag.conv {{ background: #eee7fb; color: #5b3fa0; }}</style></head><body>
<h1>Element inventory</h1>
<p class="sub">{_e(title)} · {_e(round_name)} · before formatting</p>
<p>The book as the tool sees it, before anything is formatted: a flat sequence of
elements. First how many of each, with the settings the formatted book will apply;
then the whole book, element by element. A wrong classification can be corrected
(the tool's picks are in the analysis report) — the next run keeps the correction.</p>
<h2>Counts and settings</h2>
<table><tr><th>Element</th><th class="num">Count</th><th>Recognised by</th>
<th>Settings applied</th></tr>
{count_rows}</table>
<h2 class="pb">The whole book, element by element</h2>
<p class="small">How sure the tool is of each line:
<span class="tag rule">certain</span> a rule decided ·
<span class="tag answered">answered</span> you corrected it ·
<span class="tag uncertain">tool's pick</span> the safest choice, correctable ·
<span class="tag conv">convention</span> recognised by this manuscript's own convention.</p>
<table><tr><th class="num">#</th><th>Element</th><th>Sure?</th><th>Text</th></tr>{seq_rows}</table>
</body></html>"""
