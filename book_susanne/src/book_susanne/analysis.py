"""The analysis step (PRD F3): findings about the manuscript, nothing formatted.

Technical only — it never judges or reports on the content (brief §2).
Returns plain data (JSON-serialisable) for the report and for later steps.
"""

from __future__ import annotations

import difflib
import math
import shutil
import subprocess
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from book_susanne import __version__
from book_susanne.docxread import Doc, ImageRef, Para, Table
from book_susanne.project import sha256
from book_susanne.structure import LEVEL, Structure, norm

PT_PER_CM = 28.3465
SAMPLE = 12  # locations listed per finding


def caption_name(cap: Any) -> str:
    return f"{cap.label} {cap.number}" if cap.number else f"{cap.label} (no number)"


def snippet(text: str, words: int = 9) -> str:
    w = norm(text).split()
    return " ".join(w[:words]) + (" …" if len(w) > words else "")


class _Where:
    """'in 3.3 Wie ist … — “first words of the paragraph”' for any block."""

    def __init__(self, doc: Doc, st: Structure) -> None:
        heads = {h.idx: h for h in st.headings if h.level <= 2}
        toc = set(st.toc_entries)
        self.section: dict[int, str] = {}
        self.heading = set(heads)
        current = "front matter"
        for b in doc.blocks:
            if b.idx in heads:
                current = snippet(heads[b.idx].text, 7)
            elif b.idx == st.toc_title:
                current = "typed table of contents"
            self.section[b.idx] = "typed table of contents" if b.idx in toc else current
        self.text = {p.idx: p.text for p in doc.paragraphs}

    def __call__(self, idx: int) -> str:
        quote = snippet(self.text.get(idx, ""), 7)
        if idx in self.heading:
            return f"“{quote}”"
        where = f"in “{self.section.get(idx, '?')}”"
        return f"{where} — “{quote}”" if quote else where


def _variants(items: list[tuple[int, tuple[Any, ...]]], where: _Where) -> list[dict[str, Any]]:
    by: dict[tuple[Any, ...], list[int]] = defaultdict(list)
    for idx, key in items:
        by[key].append(idx)
    ordered = sorted(by.items(), key=lambda kv: -len(kv[1]))
    return [
        {
            "look": dict(zip(("size", "bold", "italic", "font", "align"), key, strict=False)),
            "count": len(idxs),
            "where": [where(i) for i in idxs[:SAMPLE]] if n else [],
        }
        for n, (key, idxs) in enumerate(ordered)
    ]


_ALIGN = {
    "both": "justified",
    "center": "centered",
    "left": "left",
    "right": "right",
    "start": "left",
    "end": "right",
    "distribute": "justified",
}


def _look(p: Para) -> tuple[Any, ...]:
    return (p.size, p.bold, p.italic, p.font, _ALIGN.get(p.align or "left", p.align))


def inconsistencies(doc: Doc, st: Structure, where: _Where) -> list[dict[str, Any]]:
    """Appendix A section 15: elements of one kind that look different."""
    paras = {p.idx: p for p in doc.paragraphs}
    groups: dict[str, list[tuple[int, tuple[Any, ...]]]] = defaultdict(list)
    names = {
        "chapter": "Chapter titles",
        "part": "Parts at chapter level",
        "subchapter": "Numbered subchapters",
        "subheading": "Subheadings",
    }
    for h in st.headings:
        if h.how != "uncertain":
            groups[names[h.kind]].append((h.idx, _look(paras[h.idx])))
    for c in st.captions:
        p = paras[c.idx]
        groups[f"{c.kind.capitalize()} captions"].append(
            (c.idx, (p.size, p.any_bold, p.italic, p.font, _ALIGN.get(p.align or "left", p.align)))
        )
    for idx in st.source_lines:
        p = paras[idx]
        groups["Source lines under captions"].append(
            (idx, (p.size, p.bold, p.italic, p.font, _ALIGN.get(p.align or "left", p.align)))
        )
    # Front matter and the typed table of contents get their own layout.
    skip = (
        {h.idx for h in st.headings}
        | {c.idx for c in st.captions}
        | set(st.source_lines)
        | set(st.toc_entries)
        | set(st.title_lines)
    )
    start = st.first_chapter or 0
    for p in doc.paragraphs:
        if p.idx in skip or p.empty or p.idx < start:
            continue
        if p.list_item:
            groups["List items"].append((p.idx, (p.size, None, None, p.font, None)))
        elif len(p.text.strip()) > 80:
            groups["Body text"].append(
                (p.idx, (p.size, None, None, p.font, _ALIGN.get(p.align or "left", p.align)))
            )
    out = []
    for name, items in groups.items():
        variants = _variants(items, where)
        if len(variants) > 1:
            emphasis = len(
                {(v["look"]["size"], v["look"]["font"], v["look"]["align"]) for v in variants}
            ) < len(variants)
            out.append({"element": name, "variants": variants, "emphasis_differs": emphasis})
    return out


def typed_toc(doc: Doc, st: Structure) -> dict[str, Any]:
    """Appendix A 4.7: the typed table of contents against the detected headings."""
    if st.toc_title is None:
        return {"present": False}
    text = {p.idx: norm(p.text) for p in doc.paragraphs}
    entries = [text[i] for i in st.toc_entries]
    heads = [
        h.text
        for h in st.headings
        if (h.kind in ("chapter", "part", "subchapter") or h.text[:1].isdigit())
        and (st.first_chapter is None or h.idx >= st.first_chapter)
    ]
    matched, differs, missing_heading = [], [], []
    used: set[int] = set()
    for e in entries:
        exact = [k for k, h in enumerate(heads) if h == e and k not in used]
        if exact:
            used.add(exact[0])
            matched.append(exact[0])
            continue
        free = [k for k in range(len(heads)) if k not in used]
        ratio = {k: difflib.SequenceMatcher(None, e, heads[k]).ratio() for k in free}
        best = max(free, key=lambda k: ratio[k], default=None)
        if best is not None and ratio[best] >= 0.75:
            used.add(best)
            matched.append(best)
            differs.append({"typed": e, "heading": heads[best]})
        else:
            missing_heading.append(e)
    not_listed = [h for k, h in enumerate(heads) if k not in used]
    order_ok = matched == sorted(matched)
    return {
        "present": True,
        "entries": len(entries),
        "same": len(entries) - len(differs) - len(missing_heading),
        "wording_differs": differs,
        "no_heading_found": missing_heading,
        "heading_not_listed": not_listed,
        "order_ok": order_ok,
    }


def _caption_for(doc: Doc, st: Structure) -> tuple[dict[int, Any], dict[int, Any]]:
    """Map image paragraphs and tables to their caption.

    A caption belongs to the images directly above it — one caption can cover
    several images (a figure in parts) — or, failing that, to the image or
    table directly below it. A figure caption directly under a table belongs
    to that table (the author numbered it as a figure); it is flagged.
    """
    order = [b for b in doc.blocks if not (isinstance(b, Para) and b.empty and not b.images)]
    caps = {c.idx: c for c in st.captions}
    images: dict[int, Any] = {}
    tables: dict[int, Any] = {}

    def is_img(b: Para | Table) -> bool:
        return isinstance(b, Para) and bool(b.images)

    for k, b in enumerate(order):
        c = caps.get(b.idx)
        if c is None:
            continue
        if c.kind == "figure" and is_img(b) and b.idx not in images:
            images[b.idx] = c  # the image sits in the caption's own paragraph
            continue
        above = []
        n = k - 1
        while n >= 0 and is_img(order[n]) and order[n].idx not in images:
            above.append(order[n])
            n -= 1
        prev = order[k - 1] if k > 0 else None
        nxt = order[k + 1] if k + 1 < len(order) else None
        if c.kind == "figure" and above:
            for blk in above:
                images[blk.idx] = c
        elif isinstance(prev, Table) and prev.idx not in tables:
            tables[prev.idx] = c
        elif c.kind == "figure" and nxt is not None and is_img(nxt) and nxt.idx not in images:
            images[nxt.idx] = c
        elif nxt is not None and isinstance(nxt, Table) and nxt.idx not in tables:
            tables[nxt.idx] = c
    return images, tables


def reference_tables(doc: Doc, st: Structure) -> set[int]:
    """Tables that are a whole section's content right under its heading
    (an abbreviations list, a glossary) — they need no title."""
    heads = {h.idx for h in st.headings if h.level == 1}
    order = [b for b in doc.blocks if not (isinstance(b, Para) and b.empty)]
    return {
        b.idx
        for k, b in enumerate(order)
        if isinstance(b, Table) and k > 0 and order[k - 1].idx in heads
    }


def image_findings(
    doc: Doc, st: Structure, layout: dict[str, Any], where: _Where
) -> list[dict[str, Any]]:
    t = layout["page"]
    text_w = t["trim_cm"][0] - t["margins_cm"]["inside"] - t["margins_cm"]["outside"]
    min_dpi = layout.get("min_image_dpi", 300)
    caps, _ = _caption_for(doc, st)
    out = []
    n = 0
    for p in doc.all_paragraphs():
        for img in p.images:
            n += 1
            out.append(_one_image(n, p, img, caps.get(p.idx), text_w, min_dpi, where))
    return out


def _one_image(
    n: int, p: Para, img: ImageRef, cap: Any, text_w: float, min_dpi: int, where: _Where
) -> dict[str, Any]:
    w, h = img.placed_cm
    final_w = min(w, text_w) if w else text_w
    final_h = h * (final_w / w) if w else 0.0
    fmt = img.content_type.split("/")[-1].upper().replace("X-", "") or "?"
    dpi = None
    status = "vector"
    if img.px:
        dpi = round(img.px[0] / (final_w / 2.54)) if final_w else None
        status = "ok" if dpi and dpi >= min_dpi else "low"
    need_px = math.ceil(final_w / 2.54 * min_dpi)
    if img.linked:
        status, advice = (
            "linked",
            "Only linked, not stored in the file — deliver the image file itself.",
        )
    elif status == "low":
        advice = (
            f"{dpi} dpi at its print size — deliver it at least {need_px} px wide "
            f"({min_dpi} dpi at {final_w:.1f} cm)."
        )
    elif status == "vector":
        advice = "Vector image — sharp at any size."
    else:
        advice = f"{dpi} dpi at its print size — fine."
    return {
        "n": n,
        "caption": caption_name(cap) if cap else None,
        "caption_numbered": bool(cap and cap.number),
        "where": where(p.idx),
        "format": fmt,
        "px": list(img.px) if img.px else None,
        "placed_cm": [round(w, 2), round(h, 2)],
        "final_cm": [round(final_w, 2), round(final_h, 2)],
        "wider_than_text": w > text_w + 0.01,
        "dpi": dpi,
        "status": status,
        "floating": img.floating,
        "alt_text": bool(img.alt.strip()),
        "advice": advice,
    }


def page_estimate(doc: Doc, st: Structure, layout: dict[str, Any]) -> dict[str, Any]:
    """Rough page count per print version from the layout (±10%).

    A model, not a rendering: lines per paragraph from the average character
    width of the font, plus headings, images and tables. The exact count comes
    from the rendered structure preview (step 3).
    """
    pg = layout["page"]
    fm = layout["font_metrics"]
    body = layout["body"]
    text_w = (
        pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"]
    ) * PT_PER_CM
    text_h = (pg["trim_cm"][1] - pg["margins_cm"]["top"] - pg["margins_cm"]["bottom"]) * PT_PER_CM
    line = float(body["line_pt"])
    cpl = text_w / (fm["avg_char_em"] * float(body["size_pt"]))
    heads = {h.idx: h for h in st.headings}
    used = 0.0  # points used on the current page
    pages = 0

    def new_page() -> None:
        nonlocal used, pages
        if used > 0:
            pages += 1
        used = 0.0

    def add(pt: float) -> None:
        nonlocal used, pages
        while used + pt > text_h:
            take = text_h - used
            pt -= take
            pages += 1
            used = 0.0
        used += pt

    front = sorted(set(st.title_lines) | set(st.front_labels))
    pages += 2 if front else 0  # title page + imprint on its back
    toc_lines = len(st.toc_entries) + 2
    pages += math.ceil(toc_lines * line / text_h)
    for b in doc.blocks:
        if st.first_chapter is not None and b.idx < st.first_chapter:
            continue
        if isinstance(b, Table):
            rows_pt = (
                sum(max(1, math.ceil(len(p.text) / (cpl * 1.6))) for p in b.paragraphs)
                * 9
                * fm["line_height_em"]
                / max(b.cols, 1)
                * 1.15
            )
            add(rows_pt + 3 * line)
            continue
        p = b
        h = heads.get(p.idx)
        if h is not None and h.level == 1:
            new_page()
            add(text_h * layout["chapter"].get("start_offset_page", 0.25))
            add(2 * layout["chapter"]["size_pt"] * fm["line_height_em"] + 12)
            continue
        if h is not None:
            spec = layout["subchapter" if h.kind == "subchapter" else "subheading"]
            add(spec["before_pt"] + spec["size_pt"] * fm["line_height_em"] * 1.3 + spec["after_pt"])
            continue
        for img in p.images:
            w, hh = img.placed_cm
            scale = min(1.0, (text_w / PT_PER_CM) / w) if w else 1.0
            add(hh * scale * PT_PER_CM + body["after_pt"])
        if p.empty:
            continue
        lines = max(1, math.ceil(len(p.text) / cpl)) + p.text.count("\n")
        add(lines * line + (layout["list"]["between_pt"] if p.list_item else body["after_pt"]))
    new_page()
    lists = len(st.captions) + 4
    pages += math.ceil(lists * line / text_h) + 1
    pages += pages % 2  # print books have an even page count
    return {
        "pages": pages,
        "low": math.floor(pages * 0.9),
        "high": math.ceil(pages * 1.1),
        "chars_per_line": round(cpl),
        "lines_per_page": int(text_h // line),
    }


def kdp_margin(pages: int, layout: dict[str, Any]) -> dict[str, Any]:
    inside_cm = layout["page"]["margins_cm"]["inside"]
    for lo, hi, inch in layout["kdp_inside_margin_in"]:
        if lo <= pages <= hi:
            need = inch * 2.54
            return {
                "pages": pages,
                "minimum_cm": round(need, 2),
                "inside_cm": inside_cm,
                "ok": inside_cm >= need - 1e-9,
            }
    return {"pages": pages, "minimum_cm": None, "inside_cm": inside_cm, "ok": None}


def _font_file(family: str, style: str) -> str | None:
    if not shutil.which("fc-match"):
        return None
    res = subprocess.run(
        ["fc-match", "-f", "%{file}|%{family}", f"{family}:style={style}"],
        capture_output=True,
        text=True,
        check=False,
    )
    path, _, fam = res.stdout.partition("|")
    return path if family.lower() in fam.lower() and Path(path).exists() else None


def glyph_coverage(doc: Doc, family: str) -> dict[str, Any]:
    """Characters used in the text that the font doesn't have (Appendix A 2.8)."""
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        return {"run": False, "why": "fontTools not installed"}
    faces = {
        "regular": "Regular",
        "bold": "Bold",
        "italic": "Italic",
        "bold italic": "Bold Italic",
    }
    missing: dict[str, list[str]] = {}
    chars: dict[str, set[str]] = defaultdict(set)
    for p in doc.all_paragraphs():
        face = (
            "bold italic"
            if p.bold and p.italic
            else ("bold" if p.bold else ("italic" if p.italic else "regular"))
        )
        chars[face].update(c for c in p.text if c not in "\n\t\r")
        chars["regular"].update(c for c in p.text if c not in "\n\t\r")
    for face, style in faces.items():
        path = _font_file(family, style)
        if path is None:
            return {
                "run": False,
                "why": f"{family} {style} is not installed on this computer",
            }
        cmap = TTFont(path, fontNumber=0).getBestCmap()
        # Private-use characters come from symbol fonts (Wingdings, Symbol);
        # they keep their own font (Appendix A 2.7), so they are listed apart.
        gone = sorted(
            c
            for c in chars.get(face, set())
            if ord(c) not in cmap and c != "\u00ad" and not 0xE000 <= ord(c) <= 0xF8FF
        )
        if gone:
            missing[face] = [f"U+{ord(c):04X} {c}" for c in gone]
    symbols = sorted({c for cs in chars.values() for c in cs if 0xE000 <= ord(c) <= 0xF8FF})
    return {
        "run": True,
        "missing": missing,
        "symbol_characters": [f"U+{ord(c):04X}" for c in symbols],
    }


def prepare_first(
    doc: Doc,
    st: Structure,
    layout: dict[str, Any],
    where: _Where,
    images: list[dict[str, Any]],
    tables_caps: dict[int, Any],
    ref_tables: set[int],
) -> dict[str, Any]:
    paras = doc.paragraphs
    all_p = doc.all_paragraphs()
    lang = layout.get("language", "de-DE")
    langs: Counter[str] = Counter()
    for p in all_p:
        langs.update(p.langs)
    other = {
        k: v for k, v in langs.items() if k.split("-")[0].lower() != lang.split("-")[0].lower()
    }
    # a line break inside a caption sets off its source line: on purpose
    caption_idx = {c.idx for c in st.captions}
    lb = [p for p in paras if p.line_breaks and p.idx not in caption_idx]
    no_cap_tables = [t for t in doc.tables if t.idx not in tables_caps and t.idx not in ref_tables]
    return {
        "empty_paragraphs": sum(1 for p in paras if p.empty),
        "line_breaks": {
            "count": sum(p.line_breaks for p in lb),
            "paragraphs": len(lb),
            "where": [where(p.idx) for p in lb[:SAMPLE]],
        },
        "page_breaks": sum(p.page_breaks for p in paras),
        "language_tags": {"book": lang, "all": dict(langs), "other": other},
        "hidden_characters": sum(p.hidden_chars for p in all_p),
        "tracked_changes": sum(p.tracked_changes for p in all_p),
        "comments": doc.comments,
        "figures_without_caption": [i for i in images if not i["caption"]],
        "tables_without_caption": len(no_cap_tables),
        "tables_captioned_as_figures": sum(
            1 for t in doc.tables if t.idx in tables_caps and tables_caps[t.idx].kind == "figure"
        ),
        "reference_tables": len(ref_tables),
        "captions_without_number": sorted(
            {caption_name(c) + ": " + snippet(c.text, 6) for c in st.captions if not c.number}
        ),
        "floating_images": sum(1 for i in images if i["floating"]),
        "linked_images": sum(1 for i in images if i["status"] == "linked"),
        "objects": dict(doc.objects),
        "manual_sizes": sum(1 for p in paras if p.direct_size),
    }


def analyse(doc: Doc, st: Structure, layout: dict[str, Any], manuscript: Path) -> dict[str, Any]:
    where = _Where(doc, st)
    images = image_findings(doc, st, layout, where)
    _, table_caps = _caption_for(doc, st)
    ref_tables = reference_tables(doc, st)
    words = sum(len(p.text.split()) for p in doc.all_paragraphs())
    est = page_estimate(doc, st, layout)
    margin = kdp_margin(est["high"], layout)
    fonts: Counter[str] = Counter()
    for p in doc.all_paragraphs():
        fonts.update(p.fonts)
    heads = [
        {
            "level": h.level,
            "kind": h.kind,
            "text": h.text,
            "how": h.how,
            "reason": h.reason,
            "key": h.key,
            "size": h.size,
        }
        for h in st.headings
    ]
    return {
        "tool": {
            "name": "book_susanne",
            "version": __version__,
            "date": datetime.now().isoformat(timespec="seconds"),
        },
        "manuscript": {
            "file": manuscript.name,
            "sha256": sha256(manuscript),
            "page_cm": [round(x, 2) for x in doc.page_cm],
            "sections": doc.sections,
        },
        "layout": {"profile": layout.get("name"), "language": layout.get("language")},
        "counts": {
            "words": words,
            "paragraphs": sum(1 for p in doc.paragraphs if not p.empty),
            "chapters": sum(1 for h in st.headings if h.kind == "chapter"),
            "parts": sum(1 for h in st.headings if h.kind == "part"),
            "subchapters": sum(1 for h in st.headings if h.kind == "subchapter"),
            "subheadings": sum(1 for h in st.headings if h.kind == "subheading"),
            "images": len(images),
            "charts": doc.charts,
            "tables": len(doc.tables),
            "footnotes": len(doc.footnotes),
            "endnotes": len(doc.endnotes),
            "links": sum(len(p.hyperlinks) for p in doc.all_paragraphs()),
            "figure_captions": sum(1 for c in st.captions if c.kind == "figure"),
            "table_captions": sum(1 for c in st.captions if c.kind == "table"),
        },
        "structure": {
            "body_size": st.body_size,
            "headings": heads,
            "uncertain": [h for h in heads if h["how"] == "uncertain"]
            + [
                {
                    "level": h.level,
                    "kind": h.kind,
                    "text": h.text,
                    "how": h.how,
                    "reason": h.reason,
                    "key": h.key,
                    "size": h.size,
                }
                for h in st.plain
            ],
            "title_lines": [snippet(t.text) for t in doc.paragraphs if t.idx in st.title_lines],
            "has_typed_toc": st.toc_title is not None,
        },
        "styles_used": dict(doc.styles_used.most_common()),
        "fonts_used": {k: v for k, v in fonts.most_common()},
        "tables": [
            {
                "n": n + 1,
                "rows": t.rows,
                "cols": t.cols,
                "merged_cells": t.merged,
                "header_repeats": t.header_repeat,
                "width_cm": round(t.width_cm, 2) if t.width_cm else None,
                "caption": caption_name(table_caps[t.idx]) if t.idx in table_caps else None,
                "caption_is_figure": bool(
                    t.idx in table_caps and table_caps[t.idx].kind == "figure"
                ),
                "reference_list": t.idx in ref_tables,
                "where": where(t.idx),
            }
            for n, t in enumerate(doc.tables)
        ],
        "images": images,
        "prepare": prepare_first(doc, st, layout, where, images, table_caps, ref_tables),
        "inconsistencies": inconsistencies(doc, st, where),
        "typed_toc": typed_toc(doc, st),
        "glyphs": glyph_coverage(doc, layout.get("font", "Source Sans Pro")),
        "pages": {**est, "kdp_inside_margin": margin},
        "proposals": {
            "body": {k: layout["body"][k] for k in ("size_pt", "line_pt", "align", "hyphenate")},
            "body_variants": layout["body"].get("variants", []),
        },
        "levels": LEVEL,
        "min_image_dpi": layout.get("min_image_dpi", 300),
    }
