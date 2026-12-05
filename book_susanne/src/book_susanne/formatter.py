"""The formatter (PRD F6): restyle a copy of the manuscript in place.

It never retypes text. It applies styles, page setup, fields and layout; the
only changes to the text layer are the allowed changes of Appendix A
section 0 (styles, empty paragraphs, page breaks, caption numbers as fields,
generated lists, language tags, links removed on purpose, a space after a
heading number becoming a tab for the hanging indent).
"""

from __future__ import annotations

import contextlib
import copy
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt
from docx.text.paragraph import Paragraph

from book_susanne import ooxml
from book_susanne.structure import Structure, _join_break, lead_in_text, norm, quote_spans

WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
SYMBOL_FONTS = ("symbol", "wingdings", "webdings", "zapf dingbats", "marlett", "cambria math")
SPLIT_SOURCE_STYLE = "BS Caption Source"
# sentence-ending characters: a paragraph ending otherwise, followed by a
# lowercase start, is one broken sentence (2026-11-30)
TERMINAL = (".", "!", "?", ":", "\u2026", "\u201c", "\u201d", '"', "\u00bb", "\u00ab", ";")
_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*\.?)( +)(\S)")
_NUMERIC_CELL = re.compile(r"^[\s\d.,%€$£+\-–−()x×/=≈±]*\d[\s\d.,%€$£+\-–−()x×/=≈±]*$")


@dataclass
class FormatResult:
    path: Path
    headings: list[tuple[int, str]]  # (level, text) in the output, for the checker
    styled: set[str]  # paragraph texts whose look an agreed style sets
    removed_paragraphs: list[str]  # norm text, removed on purpose (typed TOC entries)
    toc_depth: int = 2  # how deep the contents go — follows the typed contents
    caption_conflicts: list[str] = field(default_factory=list)  # 7.5
    captions_numbered: int = 0
    toc_entries: list[tuple[int, str, str]] = field(default_factory=list)  # level, text, bookmark
    figure_entries: list[tuple[str, str]] = field(default_factory=list)  # caption text, bookmark
    table_entries: list[tuple[str, str]] = field(default_factory=list)
    number_tabs: set[str] = field(default_factory=set)  # headings whose number gap became a tab
    swapped: dict[str, str] = field(default_factory=dict)  # image sha256: original → delivered
    split_sources: set[str] = field(default_factory=set)  # caption sources now their own line
    list_titles: list[str] = field(default_factory=list)  # lists of figures/tables at the back
    changes: Counter[str] = field(default_factory=Counter)  # allowed change id → count (PRD 0.x)
    colon_headings: set[str] = field(default_factory=set)  # norm original text, ":" stripped (0.21)
    attr_tails: set[str] = field(default_factory=set)  # attribution lines split out of list items
    quote_italics: set[str] = field(
        default_factory=set
    )  # norm text of quotes set in italics (0.23)


# --------------------------------------------------------------------------- #
# Styles
# --------------------------------------------------------------------------- #


def _font(el: Any, name: str) -> None:
    rpr = el.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for k in list(rf.attrib):
        del rf.attrib[k]
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rf.set(qn(f"w:{attr}"), name)


def _para_style(
    doc: Any,
    name: str,
    base: str | None = None,
    *,
    size: float,
    font: str,
    bold: bool = False,
    italic: bool | None = None,
    before: float = 0,
    after: float = 0,
    line: float | None = None,
    exact: bool = False,
    align: Any = None,
    keep_next: bool = False,
    keep_lines: bool = False,
    page_break: bool = False,
    outline: int | None = None,
    hyphenate: bool = True,
    left_cm: float | None = None,
    first_cm: float | None = None,
    lang: str | None = None,
) -> Any:
    styles = doc.styles
    try:
        st = styles[name]
    except KeyError:
        st = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
    el = st.element
    # start from a clean definition: what we don't set must not linger
    for tag in ("w:pPr", "w:rPr"):
        for old in el.findall(qn(tag)):
            el.remove(old)
    if base:
        st.base_style = styles[base]
    else:
        st.base_style = None
    _font(el, font)
    st.font.size = Pt(size)
    st.font.bold = bold
    if italic is not None:
        st.font.italic = italic
    rpr = el.get_or_add_rPr()
    ooxml.child(rpr, "w:color", ooxml.RPR_ORDER, val="auto")
    if lang:
        ooxml.child(rpr, "w:lang", ooxml.RPR_ORDER, val=lang)
    pf = st.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = Pt(line) if exact else line
        if exact:
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    else:
        pf.line_spacing = 1.0
    if align is not None:
        pf.alignment = align
    pf.keep_with_next = keep_next
    pf.keep_together = keep_lines
    pf.page_break_before = page_break
    pf.widow_control = True
    if left_cm is not None:
        pf.left_indent = Cm(left_cm)
    if first_cm is not None:
        pf.first_line_indent = Cm(first_cm)
    ppr = el.get_or_add_pPr()
    if not hyphenate:
        ooxml.child(ppr, "w:suppressAutoHyphens", ooxml.PPR_ORDER)
    if outline is not None:
        ooxml.child(ppr, "w:outlineLvl", ooxml.PPR_ORDER, val=str(outline))
    st.hidden = False
    st.quick_style = True
    return st


def _char_style(doc: Any, name: str) -> Any:
    try:
        return doc.styles[name]
    except KeyError:
        return doc.styles.add_style(name, WD_STYLE_TYPE.CHARACTER)


def _table_style(doc: Any, font: str, size: float) -> str:
    """A table style with all lines and a bold header row (Q12)."""
    name = "BS Table"
    try:
        st = doc.styles[name]
    except KeyError:
        st = doc.styles.add_style(name, WD_STYLE_TYPE.TABLE)
    el = st.element
    for tag in ("w:pPr", "w:rPr", "w:tblPr", "w:tcPr", "w:tblStylePr"):
        for old in el.findall(qn(tag)):
            el.remove(old)
    tblpr = OxmlElement("w:tblPr")
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{side}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), "000000")
        borders.append(b)
    tblpr.append(borders)
    mar = OxmlElement("w:tblCellMar")
    for side, w in (("top", "60"), ("left", "85"), ("bottom", "60"), ("right", "85")):
        m = OxmlElement(f"w:{side}")
        m.set(qn("w:w"), w)
        m.set(qn("w:type"), "dxa")
        mar.append(m)
    tblpr.append(mar)
    el.append(tblpr)
    tcpr = OxmlElement("w:tcPr")
    va = OxmlElement("w:vAlign")
    va.set(qn("w:val"), "center")
    tcpr.append(va)
    el.append(tcpr)
    first = OxmlElement("w:tblStylePr")
    first.set(qn("w:type"), "firstRow")
    rpr = OxmlElement("w:rPr")
    b = OxmlElement("w:b")
    rpr.append(b)
    first.append(rpr)
    el.append(first)
    return str(el.get(qn("w:styleId")))


def setup_styles(
    doc: Any, layout: dict[str, Any], mode: str, body: tuple[float, float] | None = None
) -> dict[str, str]:
    """Create / redefine every style the book uses. Returns role → style name."""
    font = layout["font"]
    lang = layout.get("language", "de-DE")
    size, line = body or (layout["body"]["size_pt"], layout["body"]["line_pt"])
    pg = layout["page"]
    text_h_pt = (pg["trim_cm"][1] - pg["margins_cm"]["top"] - pg["margins_cm"]["bottom"]) * 28.3465
    ebook = mode == "ebook"
    # the e-book is ragged right (2026-11-30, Marijke): justified lines looked
    # stretched in Word, and e-readers set their own justification anyway
    justify = (
        WD_ALIGN_PARAGRAPH.JUSTIFY
        if layout["body"]["align"] == "justify" and not ebook
        else WD_ALIGN_PARAGRAPH.LEFT
    )

    # document defaults: the font explicitly (not the theme), size, language
    root = doc.styles.element
    rpr_default = root.find(f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}")
    if rpr_default is not None:
        rf = rpr_default.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr_default.insert(0, rf)
        for k in list(rf.attrib):
            del rf.attrib[k]
        for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
            rf.set(qn(f"w:{attr}"), font)
        ooxml.child(rpr_default, "w:sz", ooxml.RPR_ORDER, val=str(int(size * 2)))
        ooxml.child(rpr_default, "w:lang", ooxml.RPR_ORDER, val=lang)

    normal = next(
        (
            s
            for s in doc.styles
            if s.type == WD_STYLE_TYPE.PARAGRAPH and s.element.get(qn("w:default")) in ("1", "true")
        ),
        doc.styles["Normal"],
    )
    roles: dict[str, str] = {}
    _para_style(
        doc,
        normal.name,
        None,
        size=size,
        font=font,
        after=layout["body"]["after_pt"],
        line=None if ebook else line,
        exact=not ebook,
        align=justify,
        lang=lang,
    )
    roles["body"] = normal.name
    ch, sub, subh = layout["chapter"], layout["subchapter"], layout["subheading"]
    _para_style(
        doc,
        "Heading 1",
        normal.name,
        size=ch["size_pt"],
        font=font,
        bold=True,
        italic=False,
        before=0,
        after=ch.get("after_pt", 18),
        align=WD_ALIGN_PARAGRAPH.LEFT,
        keep_next=True,
        keep_lines=True,
        page_break=ebook and ch.get("new_page", True),  # print: the spacer breaks
        outline=0,
        hyphenate=False,
    )
    _para_style(
        doc,
        "Heading 2",
        normal.name,
        size=sub["size_pt"],
        font=font,
        bold=True,
        italic=False,
        before=sub["before_pt"],
        after=sub["after_pt"],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        keep_next=True,
        keep_lines=True,
        outline=1,
        hyphenate=False,
    )
    _para_style(
        doc,
        "Heading 3",
        normal.name,
        size=subh["size_pt"],
        font=font,
        bold=True,
        italic=False,
        before=subh["before_pt"],
        after=subh["after_pt"],
        align=WD_ALIGN_PARAGRAPH.LEFT,
        keep_next=True,
        keep_lines=True,
        outline=2,
        hyphenate=False,
    )
    roles.update(h1="Heading 1", h2="Heading 2", h3="Heading 3")
    # an empty spacer starts each chapter on a new page, start_offset_page down
    # (Q1/Q2 said a quarter page; 0.12 since 2026-11-30 — that was too deep);
    # space-before at the top of a page is dropped by some layout engines
    _para_style(
        doc,
        "BS Gen Spacer",
        normal.name,
        size=1,
        font=font,
        before=0,
        after=0,
        line=max(1.0, text_h_pt * ch.get("start_offset_page", 0.12)),
        exact=True,
        keep_next=True,
        page_break=ch.get("new_page", True),
        hyphenate=False,
    )
    roles["spacer"] = "BS Gen Spacer"
    cap = layout["caption"]
    fig_cfg = layout.get("figure", {})
    _para_style(
        doc,
        "Caption",
        normal.name,
        size=cap["size_pt"],
        font=font,
        before=fig_cfg.get("caption_gap_pt", 0),
        after=cap.get("after_pt", 8),
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        hyphenate=False,
    )
    roles["caption"] = "Caption"
    _para_style(
        doc,
        "BS Source",
        normal.name,
        size=cap["source_size_pt"],
        font=font,
        after=8,
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
    )
    roles["source"] = "BS Source"
    # a source split off its caption at the line break (0.16): looks the same,
    # but its own style tells the checker it was one paragraph in the original
    _para_style(
        doc,
        SPLIT_SOURCE_STYLE,
        "BS Source",
        size=cap["source_size_pt"],
        font=font,
        after=8,
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
    )
    roles["caption_source"] = SPLIT_SOURCE_STYLE
    _para_style(
        doc,
        "BS Figure",
        normal.name,
        size=size,
        font=font,
        before=fig_cfg.get("before_pt", 6),
        after=fig_cfg.get("after_pt", 4),
        line=None,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        keep_next=True,
    )
    roles["figure"] = "BS Figure"
    lead = layout.get("lead_in", {})
    _para_style(
        doc,
        "BS Lead-in",
        normal.name,
        size=size,
        font=font,
        before=lead.get("before_pt", 12),
        after=layout["body"]["after_pt"],
        line=layout["body"]["line_pt"],
        exact=True,
        keep_next=True,
    )
    roles["lead_in"] = "BS Lead-in"
    tab = layout["table"]
    _para_style(
        doc,
        "BS Table Text",
        normal.name,
        size=tab["size_pt"],
        font=font,
        after=0,
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
    )
    roles["table_text"] = "BS Table Text"
    roles["table"] = _table_style(doc, font, tab["size_pt"])
    lst = layout["list"]
    _para_style(
        doc,
        "List Paragraph",
        normal.name,
        size=size,
        font=font,
        after=lst["between_pt"],
        line=None if ebook else line,
        exact=not ebook,
        align=justify,
    )
    roles["list"] = "List Paragraph"
    _para_style(
        doc,
        "footnote text",
        normal.name,
        size=layout["footnote"]["size_pt"],
        font=font,
        after=0,
        line=None,
        align=justify,
    )
    src = layout["sources"]
    _para_style(
        doc,
        "BS Sources",
        normal.name,
        size=src["size_pt"],
        font=font,
        after=4,
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        left_cm=0.75 if src.get("hanging_indent") else None,
        first_cm=-0.75 if src.get("hanging_indent") else None,
    )
    roles["sources"] = "BS Sources"
    _para_style(
        doc,
        "BS Imprint",
        normal.name,
        size=layout.get("front", {}).get("imprint_size_pt", 9),
        font=font,
        after=4,
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        keep_next=True,  # the imprint (incl. the Hinweis) stays on one page
    )
    roles["imprint"] = "BS Imprint"
    _para_style(
        doc,
        "BS Front Title",
        normal.name,
        size=layout.get("front", {}).get("title_size_pt", 16),
        font=font,
        bold=True,
        before=text_h_pt * layout.get("front", {}).get("title_offset_page", 0.25),
        after=18,
        align=WD_ALIGN_PARAGRAPH.CENTER,
        keep_next=True,
        page_break=True,
        hyphenate=False,
    )
    roles["front_title"] = "BS Front Title"
    _para_style(
        doc,
        "BS Front Text",
        normal.name,
        size=12,
        font=font,
        after=8,
        line=None,
        align=WD_ALIGN_PARAGRAPH.CENTER,
    )
    roles["front_text"] = "BS Front Text"
    _para_style(
        doc,
        "BS Register Title",
        normal.name,
        size=ch["size_pt"],
        font=font,
        bold=True,
        before=0,
        after=18,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        keep_next=True,
        page_break=True,
        hyphenate=False,
    )
    roles["register_title"] = "BS Register Title"
    _para_style(
        doc,
        "BS Gen Register Title",
        normal.name,
        size=ch["size_pt"],
        font=font,
        bold=True,
        before=0,
        after=18,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        keep_next=True,
        page_break=True,
        hyphenate=False,
    )
    roles["gen_title"] = "BS Gen Register Title"
    for lvl, indent in ((1, 0.0), (2, 0.5), (3, 1.0)):
        st = _para_style(
            doc,
            f"toc {lvl}",
            normal.name,
            size=size,
            font=font,
            bold=(lvl == 1),
            after=2 if lvl >= 2 else 4,
            before=4 if lvl == 1 else 0,
            line=None,
            align=WD_ALIGN_PARAGRAPH.LEFT,
            left_cm=indent,
            hyphenate=False,
        )
        _right_tab(st, layout, dots=False)
    st = _para_style(
        doc,
        "table of figures",
        normal.name,
        size=size,
        font=font,
        after=2,
        line=None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        left_cm=1.0,  # hanging indent: a caption that wraps stays aligned
        first_cm=-1.0,
        hyphenate=False,
    )
    _right_tab(st, layout, dots=False)
    _para_style(doc, "Footer", normal.name, size=9, font=font, after=0, line=None)
    _char_style(doc, "Hyperlink")
    return roles


def _right_tab(st: Any, layout: dict[str, Any], dots: bool) -> None:
    pg = layout["page"]
    width_cm = pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"]
    ppr = st.element.get_or_add_pPr()
    tabs = ooxml.child(ppr, "w:tabs", ooxml.PPR_ORDER)
    for old in list(tabs):
        tabs.remove(old)
    t = OxmlElement("w:tab")
    t.set(qn("w:val"), "right")
    if dots:
        t.set(qn("w:leader"), "dot")
    t.set(qn("w:pos"), str(int(width_cm * 566.93)))
    tabs.append(t)
    # a long entry wraps 0.75 cm before the page-number column, so there is
    # always clear air between the text and the number (2026-11-30, Marijke)
    ind = ooxml.child(ppr, "w:ind", ooxml.PPR_ORDER)
    gap_cm = layout.get("toc", {}).get("number_gap_cm", 0.75)
    ind.set(qn("w:right"), str(int(gap_cm * 566.93)))


# --------------------------------------------------------------------------- #
# Paragraph-level work
# --------------------------------------------------------------------------- #

KEEP_RUN_PROPS = {
    "b",
    "bCs",
    "i",
    "iCs",
    "caps",
    "smallCaps",
    "strike",
    "dstrike",
    "vanish",
    "color",
    "highlight",
    "u",
    "vertAlign",
    "lang",
    "rStyle",
    "rFonts",
    "shd",
}


def _clean_run(r: Any, lang: str, keep_size: bool = False) -> None:
    """Manual font and size go (styles take over, 0.2); emphasis stays; symbol fonts stay."""
    rp = r.find(qn("w:rPr"))
    if rp is None:
        return
    rf = rp.find(qn("w:rFonts"))
    if rf is not None:
        fonts = " ".join(str(v) for v in rf.attrib.values()).lower()
        if not any(s in fonts for s in SYMBOL_FONTS):
            rp.remove(rf)
    for tag in ("sz", "szCs", "kern", "spacing", "w", "position"):
        if keep_size and tag in ("sz", "szCs"):
            continue
        for el in rp.findall(qn(f"w:{tag}")):
            rp.remove(el)
    lg = rp.find(qn("w:lang"))
    if lg is not None:
        lg.set(qn("w:val"), lang)


def _clean_paragraph(p: Any, keep: tuple[str, ...] = ()) -> None:
    """Drop manual paragraph formatting so the style decides (0.2)."""
    pp = p.find(qn("w:pPr"))
    if pp is None:
        return
    for tag in (
        "spacing",
        "ind",
        "jc",
        "keepNext",
        "keepLines",
        "pageBreakBefore",
        "widowControl",
        "contextualSpacing",
        "outlineLvl",
        "suppressAutoHyphens",
        "tabs",
        "snapToGrid",
        "adjustRightInd",
    ):
        if tag in keep:
            continue
        for el in pp.findall(qn(f"w:{tag}")):
            pp.remove(el)
    prp = pp.find(qn("w:rPr"))
    if prp is not None:
        for tag in ("rFonts", "sz", "szCs"):
            for el in prp.findall(qn(f"w:{tag}")):
                prp.remove(el)


def _style_name(p: Any, doc: Any) -> str:
    style = Paragraph(p, doc._body).style
    return str(style.name) if style is not None and style.name else ""


def _keep_list_numbering(p: Any, doc: Any) -> bool:
    """A list item stays a list item when its style changes: numbering that came
    from the old style is copied onto the paragraph first (5.1)."""
    pp = p.find(qn("w:pPr"))
    if pp is not None and pp.find(qn("w:numPr")) is not None:
        return True
    style = Paragraph(p, doc._body).style
    while style is not None:
        num = style.element.find(f"{qn('w:pPr')}/{qn('w:numPr')}")
        if num is not None:
            import copy as _copy

            ooxml.ppr(p).append(_copy.deepcopy(num))
            ooxml.sort_children(ooxml.ppr(p), ooxml.PPR_ORDER)
            return True
        style = style.base_style
    return False


def _para_text(p: Any) -> str:
    """A paragraph's visible text the way the checker reads it: line breaks and
    tabs as whitespace, text boxes and deleted text left out."""
    out: list[str] = []
    for r in p.iter(qn("w:r")):
        if r.getparent().tag == qn("w:del") or any(
            a.tag == qn("w:txbxContent") for a in r.iterancestors()
        ):
            continue
        for c in r:
            tag = ooxml._local(c)
            if tag == "t":
                out.append(c.text or "")
            elif tag in ("br", "cr") and c.get(qn("w:type")) not in ("page", "column"):
                out.append("\n")
            elif tag == "tab":
                out.append("\t")
            elif tag == "noBreakHyphen":
                out.append("\u2011")
            elif tag == "sym":  # as the reader shows it (a Wingdings arrow → its code)
                with contextlib.suppress(ValueError):
                    out.append(chr(int(c.get(qn("w:char")) or "", 16)))
    return "".join(out)


def _merge_label_runs(p: Any, label_end: int) -> None:
    """Join the plain text runs that make up a caption's label ('Abbildung 3.4:')
    into one, so its number can become a field even when Word split it."""
    runs = _text_runs(p)
    pos = 0
    group: list[Any] = []
    for r in runs:
        rt = "".join(t.text or "" for t in r.findall(qn("w:t")))
        if pos >= label_end:
            break
        if not ooxml.plain_text_run(r):
            return
        group.append(r)
        pos += len(rt)
    if len(group) < 2:
        return
    first = group[0]
    texts = ["".join(t.text or "" for t in r.findall(qn("w:t"))) for r in group]
    for t in first.findall(qn("w:t")):
        first.remove(t)
    t_el = OxmlElement("w:t")
    t_el.set(qn("xml:space"), "preserve")
    t_el.text = "".join(texts)
    first.append(t_el)
    for r in group[1:]:
        r.getparent().remove(r)


def _set_style(p: Any, doc: Any, name: str) -> None:
    Paragraph(p, doc._body).style = doc.styles[name]


def _strip_edge_breaks(p: Any) -> int:
    """Line breaks at the very start or end of a paragraph are layout artefacts."""
    removed = 0

    def runs() -> list[Any]:
        return [r for r in p.iter(qn("w:r"))]

    for edge in (0, -1):
        while True:
            rs = [
                r
                for r in runs()
                if any(
                    ooxml._local(c)
                    in (
                        "t",
                        "br",
                        "tab",
                        "drawing",
                        "sym",
                        "fldChar",
                        "instrText",
                        "footnoteReference",
                        "pict",
                    )
                    for c in r
                )
            ]
            if not rs:
                break
            r = rs[edge]
            content = [c for c in r if ooxml._local(c) != "rPr"]
            target = content[edge] if content else None
            if (
                target is not None
                and ooxml._local(target) == "br"
                and target.get(qn("w:type")) in (None, "textWrapping")
            ):
                r.remove(target)
                removed += 1
                continue
            if (
                target is not None
                and ooxml._local(target) == "t"
                and not (target.text or "").strip("  ")
                and len(content) == 1
            ):
                break
            break
    return removed


def _join_soft_breaks(el: Any) -> int:
    """The author's stray mid-sentence line breaks become spaces (0.26);
    structure._join_break decides, a word divided at the line end joins
    directly. Deliberate breaks (quote attributions, header lines) stay."""
    brs = [b for b in el.iter(qn("w:br")) if b.get(qn("w:type")) in (None, "textWrapping")]
    if not brs:
        return 0
    segs: list[str] = []
    cur = ""
    brset = set(map(id, brs))
    for node in el.iter():
        if node.tag == qn("w:t") and node.text:
            cur += node.text
        elif id(node) in brset:
            segs.append(cur)
            cur = ""
    segs.append(cur)
    joined = 0
    for i, br in enumerate(brs):
        run = br.getparent()
        if run is not None and run.find(f"{qn('w:rPr')}/{qn('w:i')}") is not None:
            continue  # a quote's or letter's display break
        before = "\n".join(segs[: i + 1])
        after = "\n".join(segs[i + 1 :])
        how = _join_break(before, after)
        if how is None:
            continue
        parent = br.getparent()
        if parent is None:
            continue
        if (
            how == " "
            and not before.endswith((" ", "\u00a0"))
            and not after.startswith((" ", "\u00a0"))
        ):
            t = OxmlElement("w:t")
            t.set(qn("xml:space"), "preserve")
            t.text = " "
            parent.insert(list(parent).index(br), t)
        parent.remove(br)
        joined += 1
    return joined


def _remove_page_breaks(p: Any) -> int:
    n = 0
    for br in list(p.iter(qn("w:br"))):
        if br.get(qn("w:type")) == "page":
            br.getparent().remove(br)
            n += 1
    return n


def _strip_edge_spaces(p: Any) -> int:
    """Stray spaces or tabs at the very start or end of a paragraph are typos;
    the word-for-word checks ignore whitespace, so they may go (0.20). The walk
    stops at the first non-text content (a symbol, an equation, an image, a
    break, a field) — only a true text edge is trimmed. Bit 2 of the result:
    the paragraph had a stray LEADING space, the manuscript's way of
    "indenting" a line under a bullet; the caller re-indents it properly."""
    content = (
        qn("w:t"),
        qn("w:sym"),
        qn("w:drawing"),
        qn("w:object"),
        qn("w:pict"),
        qn("w:br"),
        qn("w:fldChar"),
        "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath",
    )
    nodes = [el for el in p.iter() if el.tag in content]
    changed = 0
    leading = False
    for el in nodes:
        if el.tag != qn("w:t"):
            break
        if not el.text:
            continue
        new = el.text.lstrip(" \t\u00a0")
        if new != el.text:
            el.text = new
            changed = 1
            leading = True
        if new:
            break
    for el in reversed(nodes):
        if el.tag != qn("w:t"):
            break
        if not el.text:
            continue
        new = el.text.rstrip(" \t\u00a0")
        if new != el.text:
            el.text = new
            changed = 1
        if new:
            break
    return changed | (2 if leading else 0)


def _is_italic_para(el: Any) -> bool:
    """Every text run in the paragraph is italic (and there is text)."""
    runs = [
        r for r in el.iter(qn("w:r")) if "".join(t.text or "" for t in r.iter(qn("w:t"))).strip()
    ]
    return bool(runs) and all(
        (i := r.find(f"{qn('w:rPr')}/{qn('w:i')}")) is not None
        and i.get(qn("w:val")) not in ("0", "false")
        for r in runs
    )


def _is_coloured_para(el: Any) -> bool:
    """Most of the paragraph's text carries an explicit non-black colour — the
    look the manuscript gives a quote's attribution line (a stray black run,
    like a comma, does not change that)."""
    coloured = plain = 0
    for r in el.iter(qn("w:r")):
        text = "".join(t.text or "" for t in r.iter(qn("w:t")))
        n = len(text.replace(" ", ""))
        if not n:
            continue
        c = r.find(f"{qn('w:rPr')}/{qn('w:color')}")
        if c is None or str(c.get(qn("w:val"))).lower() in ("000000", "auto"):
            plain += n
        else:
            coloured += n
    return coloured > plain


def _is_attribution(el: Any, max_chars: int = 160) -> bool:
    """A quote's attribution: a short coloured italic line. A long coloured
    paragraph is quote text the manuscript coloured itself (2026-11-30)."""
    return (
        _is_italic_para(el) and _is_coloured_para(el) and 0 < len(norm(_para_text(el))) <= max_chars
    )


def _attr_after_quote(prev: Any, el: Any, max_chars: int) -> bool:
    """A plain short line directly under an all-italic quote, not closed by a
    full stop, reads as the quote's attribution too — some manuscripts set the
    name without colour or italics (2026-12-02, Marijke)."""
    if prev is None or not _is_italic_para(prev):
        return False
    t = norm(_para_text(el))
    ends = t.rstrip('\u201c\u201d"\u00bb\u00ab').endswith((".", "!", "?", ":", "\u2026"))
    return 0 < len(t) <= max_chars and not ends


def _is_empty(el: Any) -> bool:
    if el.tag != qn("w:p"):
        return False
    if "".join(t.text or "" for t in el.iter(qn("w:t"))).strip():
        return False
    for tag in (
        "w:drawing",
        "w:pict",
        "w:object",
        "w:footnoteReference",
        "w:endnoteReference",
        "w:sym",
        "w:fldChar",
    ):
        if el.find(f".//{qn(tag)}") is not None:
            return False
    pp = el.find(qn("w:pPr"))
    if pp is not None and pp.find(qn("w:sectPr")) is not None:
        return False
    math = "{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath"
    return el.find(f".//{math}") is None


def _text_runs(p: Any) -> list[Any]:
    return [r for r in p.iter(qn("w:r")) if r.find(qn("w:t")) is not None]


def _number_to_tab(p: Any) -> bool:
    """'3.1 Titel' → '3.1<tab>Titel' for the hanging indent (Q3). Only when the
    number and the gap sit in one plain run."""
    for r in _text_runs(p):
        t = r.find(qn("w:t"))
        text = (t.text or "") if t is not None else ""
        if t is not None and not text.strip():
            continue
        # converted on an earlier run: the run is the bare number with the
        # tab already in it — nothing to change, the formatting re-applies
        if (
            t is not None
            and re.fullmatch(r"\d+(?:\.\d+)*\.?", text.strip())
            and any(c.tag == qn("w:tab") for c in r)
        ):
            return True
        if t is None or not ooxml.plain_text_run(r):
            return False
        m = _NUMBERED.match(text)
        if not m:
            return False
        number = m.group(1)
        rest = text[m.end(2) :]
        t.text = number
        tab = OxmlElement("w:tab")
        r.append(tab)
        t2 = OxmlElement("w:t")
        t2.set(qn("xml:space"), "preserve")
        t2.text = rest
        r.append(t2)
        return True
    return False


def _hanging(p: Any, number: str, size_pt: float) -> None:
    """Indent so a second heading line starts under the text, not the number."""
    width_cm = max(0.9, (len(number) + 1) * size_pt * 0.55 / 28.3465)
    pf = ooxml.ppr(p)
    ind = ooxml.child(pf, "w:ind", ooxml.PPR_ORDER)
    ind.set(qn("w:left"), str(int(width_cm * 566.93)))
    ind.set(qn("w:hanging"), str(int(width_cm * 566.93)))
    tabs = ooxml.child(pf, "w:tabs", ooxml.PPR_ORDER)
    t = OxmlElement("w:tab")
    t.set(qn("w:val"), "left")
    t.set(qn("w:pos"), str(int(width_cm * 566.93)))
    tabs.append(t)


def _caption(
    p: Any,
    doc: Any,
    label_words: list[str],
    seq_name: str,
    expected: str,
    chapter: str | None,
    conflicts: list[str],
    restart: bool,
) -> bool:
    """Bold label, regular text (Q10); the typed number becomes a SEQ field that
    shows the same number — only if it does (7.5). Source after a line break: 8 pt."""
    if any((i.text or "").strip().startswith("SEQ") for i in p.iter(qn("w:instrText"))):
        return True  # numbered on an earlier run: the field stays as it is
    runs = _text_runs(p)
    text = "".join("".join(t.text or "" for t in r.findall(qn("w:t"))) for r in runs)
    lead = len(text) - len(text.lstrip())
    words = "|".join(re.escape(w) for w in label_words)
    m = re.match(rf"\s*(?:{words})\s*(\d+(?:\.\d+)*)?\s*[:.\-–—]?", text)
    if not m:
        return False
    label_end = m.end()
    number = m.group(1)
    _merge_label_runs(p, label_end)
    runs = _text_runs(p)
    # bold label, regular rest — split runs at the label end
    pos = 0
    for r in runs:
        rt = "".join(t.text or "" for t in r.findall(qn("w:t")))
        start, end = pos, pos + len(rt)
        pos = end
        if start < label_end < end and ooxml.plain_text_run(r):
            second = ooxml.split_run(r, label_end - start)
            _bold(r, True)
            _bold(second, False)
        elif end <= label_end:
            _bold(r, True)
        else:
            _bold(r, False)
    numbered = False
    if number and chapter is not None:
        parts = number.split(".")
        if len(parts) == 2 and parts[0] == chapter and parts[1] == expected:
            numbered = _number_field(p, number, parts[1], seq_name, lead, restart)
            if not numbered:
                conflicts.append(
                    f"“{norm(text)[:60]}” — the number is split over several "
                    "pieces of formatting, so it stays typed"
                )
        else:
            conflicts.append(
                f"“{norm(text)[:60]}” — the automatic number would be "
                f"{chapter}.{expected}; left as typed"
            )
    return numbered


def _bold(r: Any, on: bool) -> None:
    rp = ooxml.rpr(r)
    for tag in ("b", "bCs"):
        el = rp.find(qn(f"w:{tag}"))
        if el is None:
            el = OxmlElement(f"w:{tag}")
            rp.append(el)
        el.set(qn("w:val"), "1" if on else "0")
    ooxml.sort_children(rp, ooxml.RPR_ORDER)


def _number_field(
    p: Any, number: str, seq_value: str, seq_name: str, lead: int, restart: bool
) -> bool:
    """Replace the typed sequence part of 'x.y' by a SEQ field showing 'y'."""
    for r in _text_runs(p):
        t = r.find(qn("w:t"))
        if t is None:
            continue
        text = t.text or ""
        i = text.find(number)
        if i < 0 or not ooxml.plain_text_run(r):
            continue
        cut = i + len(number) - len(seq_value)
        tail_start = i + len(number)
        before, after = text[:cut], text[tail_start:]
        t.text = before
        props = r.find(qn("w:rPr"))
        # the chapter's first field restarts the count explicitly: Word and
        # LibreOffice both honour \r (LibreOffice ignores the \s chapter switch)
        reset = f" \\r {seq_value}" if restart else ""
        new = ooxml.field_runs(f"SEQ {seq_name} \\* ARABIC{reset}", seq_value, props)
        anchor = r
        for el in new:
            anchor.addnext(el)
            anchor = el
        if after:
            anchor.addnext(ooxml.run(after, props))
        return True
    return False


def _split_leading_image(p: Any, doc: Any, style: str) -> bool:
    """An image at the start of a caption's paragraph, then a line break, then the
    caption: the image moves into its own figure paragraph above (0.16), so it is
    centred like every other figure and the caption stays a caption."""
    kids = list(p)
    lead: list[Any] = []
    for r in kids:
        if r.tag == qn("w:pPr"):
            continue
        if "".join(x.text or "" for x in r.iter(qn("w:t"))).strip():
            return False  # text before any break: the image is inside the caption text
        brs = [c for c in r.iter(qn("w:br")) if c.get(qn("w:type")) in (None, "textWrapping")]
        if brs and any(e.find(f".//{qn('w:drawing')}") is not None for e in [*lead, r]):
            new = OxmlElement("w:p")
            _set_style(new, doc, style)
            for e in lead:
                new.append(e)
            if r.find(f".//{qn('w:drawing')}") is not None:
                for b in brs:
                    b.getparent().remove(b)
                new.append(r)
            else:
                for b in brs:
                    b.getparent().remove(b)
                if not any(c.tag != qn("w:rPr") for c in r):
                    p.remove(r)
            p.addprevious(new)
            return True
        lead.append(r)
    return False


def _has_content(e: Any) -> bool:
    """Visible text, an image, a text box or an equation."""
    if "".join(t.text or "" for t in e.iter(qn("w:t"))).strip():
        return True
    return any(
        e.find(f".//{tag}") is not None or e.tag == tag
        for tag in (qn("w:drawing"), qn("w:pict"), qn("w:object"), qn("w:sym"))
    )


def _split_source(p: Any, doc: Any, style: str) -> Any:
    """A source after a line break inside a caption becomes its own paragraph in
    the source style (0.16): it looks the same, and the list of figures then
    shows only the caption. Returns the new paragraph, or None."""
    return _split_at_break(p, doc, style, keep_next=True)


def _split_at_break(p: Any, doc: Any, style: str | None, keep_next: bool = False) -> Any:
    """Split a paragraph at its first line break that follows text: what comes
    after becomes a new paragraph — in `style`, or with the same paragraph
    properties (a list item's continuation without a second bullet). Returns
    the new paragraph, or None."""
    kids = list(p)
    seen_text = False
    for n, r in enumerate(kids):
        if r.tag != qn("w:r"):
            seen_text = seen_text or bool("".join(x.text or "" for x in r.iter(qn("w:t"))).strip())
            continue
        br = None
        for c in r:
            if c.tag == qn("w:t") and (c.text or "").strip():
                seen_text = True
            elif (
                seen_text and c.tag == qn("w:br") and c.get(qn("w:type")) in (None, "textWrapping")
            ):
                br = c
                break
        if br is None:
            continue
        rest_in_run = list(br.itersiblings())
        later = kids[n + 1 :]
        if not any(_has_content(e) for e in [*rest_in_run, *later]):
            return None
        new = OxmlElement("w:p")
        if style is not None:
            _set_style(new, doc, style)
        else:
            pp = p.find(qn("w:pPr"))
            if pp is not None:
                npp = copy.deepcopy(pp)
                ooxml.remove_children(npp, "w:sectPr")
                num = npp.find(qn("w:numPr"))
                if num is not None:
                    ooxml.remove_children(num, "w:ilvl")
                    ooxml.child(num, "w:numId", val="0")
                new.append(npp)
        if rest_in_run:
            tail = copy.deepcopy(r)
            for c in list(tail):
                if c.tag != qn("w:rPr"):
                    tail.remove(c)
            for c in rest_in_run:
                tail.append(c)  # moves them out of the caption's run
            new.append(tail)
        r.remove(br)
        if not any(c.tag != qn("w:rPr") for c in r):
            p.remove(r)
        for e in later:
            if e.tag == qn("w:pPr"):
                continue
            new.append(e)
        # leading spaces of the new line went with the break — only when the
        # line starts with text (a space after a symbol or tab stays)
        first = next((c for r_ in new.iter(qn("w:r")) for c in r_ if c.tag != qn("w:rPr")), None)
        if first is not None and first.tag == qn("w:t") and first.text:
            first.text = first.text.lstrip()
        if keep_next:
            Paragraph(p, doc._body).paragraph_format.keep_with_next = True
        p.addnext(new)
        return new
    return None


def _all_text_runs_bold(p: Any) -> bool:
    runs = [r for r in p.findall(qn("w:r")) if r.find(qn("w:t")) is not None]
    return bool(runs) and all(
        (b := r.find(f"{qn('w:rPr')}/{qn('w:b')}")) is not None
        and b.get(qn("w:val")) not in ("0", "false")
        for r in runs
    )


def _split_tail(p: Any, doc: Any) -> Any | None:
    """Move everything after the paragraph's LAST line break into a fresh
    paragraph that follows it; the break itself goes. Returns the new
    paragraph, or None when there is no break."""
    brs = [
        b
        for b in p.iter(qn("w:br"))
        if b.get(qn("w:type")) in (None, "textWrapping") and b.getparent().getparent() is p
    ]
    if not brs:
        return None
    br = brs[-1]
    run = br.getparent()
    new_p = OxmlElement("w:p")
    rpr = run.find(qn("w:rPr"))
    after = []
    seen = False
    for child in list(run):
        if child is br:
            seen = True
            continue
        if seen:
            after.append(child)
    if after:
        nr = OxmlElement("w:r")
        if rpr is not None:
            nr.append(copy.deepcopy(rpr))
        for c in after:
            run.remove(c)
            nr.append(c)
        new_p.append(nr)
    run.remove(br)
    started = False
    for child in list(p):
        if child is run:
            started = True
            continue
        if started and child.tag != qn("w:pPr"):
            p.remove(child)
            new_p.append(child)
    p.addnext(new_p)
    return new_p


def _ebook_paragraphs(
    doc: Any,
    changes: Counter[str],
    attr_max: int = 120,
    lead_style: str | None = None,
    body_style: str | None = None,
    attr_tails: set[str] | None = None,
    sources_items: set[Any] | None = None,
) -> None:
    """E-book: every manual line break becomes a paragraph break (0.5) — headings
    excepted (a split heading would be two headings; 13.2 reports one)."""
    for p in list(doc.element.body.iter(qn("w:p"))):
        if any(a.tag == qn("w:txbxContent") for a in p.iterancestors()):
            continue
        ps = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}")
        style = str(ps.get(qn("w:val"))) if ps is not None else ""
        if style.lower().startswith(("heading", "berschrift", "toc", "tableoffigures")):
            continue
        if p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is not None or style.startswith("List"):
            # a list item keeps its line breaks: the text under the bullet
            # belongs to the item and keeps its hanging indent (2026-11-30).
            # Exception: a trailing attribution line steps out of the list
            # (the Marc Thiery source); _multiline ignored this break, so the
            # list spacing matches on a re-run.
            tail_p = None
            if not (sources_items and p in sources_items):
                # a source entry also mixes italic titles and short lines —
                # only real quote items give up their attribution (2026-12-04)
                tail_p = _split_attr_tail_of_item(p, doc, attr_max, changes)
            if tail_p is not None and attr_tails is not None:
                attr_tails.add(norm(_para_text(tail_p)))
            if tail_p is not None and body_style is not None:
                _set_style(tail_p, doc, body_style)
                sp0 = ooxml.child(ooxml.ppr(p), "w:spacing", ooxml.PPR_ORDER)
                sp0.set(qn("w:after"), "0")
                ooxml.child(ooxml.ppr(p), "w:keepNext", ooxml.PPR_ORDER)
            continue
        if _is_italic_para(p):
            # quotes and letters keep their line breaks too — a split quote
            # showed as a blank line inside it (2026-11-30, critical)
            continue
        changes["0.14"] += _strip_edge_breaks(p)
        in_cell = any(a.tag == qn("w:tc") for a in p.iterancestors())
        cur = p
        while (new := _split_at_break(cur, doc, None)) is not None:
            changes["0.5"] += 1
            # several breaks in a row: the next ones now open the new paragraph
            changes["0.14"] += _strip_edge_breaks(new)
            # the split exposes cur's true end: trim it, as the main pass will
            # on the next run — and so the terminal check below judges the
            # text, not a stray trailing space
            changes["0.20"] += 1 if _strip_edge_spaces(cur) else 0
            figure = new.find(f".//{qn('w:drawing')}") is not None and not _para_text(new).strip()
            # judge the piece by its first line: the rest of the original
            # paragraph (further breaks) still hangs behind it
            first_line = norm(_para_text(new).split("\n")[0])
            plain_attr = (
                _is_italic_para(cur)
                and 0 < len(first_line) <= attr_max
                and not first_line.rstrip('\u201c\u201d"\u00bb\u00ab').endswith(
                    (".", "!", "?", ":", "\u2026")
                )
            )
            if (
                lead_style is not None
                and not in_cell
                and not _is_italic_para(cur)
                and (body_style is None or _style_name(cur, doc) == body_style)
                and not _is_attribution(cur, attr_max)
                and not _attr_after_quote(_prev_para(cur), cur, attr_max)
                and not _is_attribution(cur, attr_max)
                and not _attr_after_quote(_prev_para(cur), cur, attr_max)
                and lead_in_text(norm(_para_text(cur)), _all_text_runs_bold(cur))
            ):
                # the split-off first line reads as a tussenkopje: style it
                # now, so a re-run (which sees it standalone) agrees
                _set_style(cur, doc, lead_style)
            if figure and any(st.name == "BS Figure" for st in doc.styles):
                _set_style(new, doc, "BS Figure")
            elif not in_cell and (
                _is_attribution(new, attr_max)
                or plain_attr
                or (
                    norm(_para_text(new))[:1].islower()
                    and not norm(_para_text(cur)).endswith(TERMINAL)
                )
            ):
                # a split-off coloured name stays bound to its quote, and a
                # split that lands mid-sentence stays at line distance too
                sp = ooxml.child(ooxml.ppr(cur), "w:spacing", ooxml.PPR_ORDER)
                sp.set(qn("w:after"), "0")
                ooxml.child(ooxml.ppr(cur), "w:keepNext", ooxml.PPR_ORDER)
            cur = new
        if (
            cur is not p
            and lead_style is not None
            and not in_cell
            and not _is_italic_para(cur)
            and (body_style is None or _style_name(cur, doc) == body_style)
            and lead_in_text(norm(_para_text(cur)), _all_text_runs_bold(cur))
        ):
            # the piece after the LAST break can be a tussenkopje too
            _set_style(cur, doc, lead_style)


def _tables(doc: Any, roles: dict[str, str], layout: dict[str, Any], mode: str) -> set[str]:
    """All tables: the agreed table style, header row repeating and bold (Q12).
    Returns the header cells' texts (their bold is the agreed style's)."""
    header_texts: set[str] = set()
    pg = layout["page"]
    text_w_twips = int(
        (pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"]) * 566.93
    )
    for tbl in doc.element.body.iter(qn("w:tbl")):
        tblpr = tbl.find(qn("w:tblPr"))
        if tblpr is None:
            tblpr = OxmlElement("w:tblPr")
            tbl.insert(0, tblpr)
        for old in tblpr.findall(qn("w:tblStyle")) + tblpr.findall(qn("w:tblBorders")):
            tblpr.remove(old)
        ts = OxmlElement("w:tblStyle")
        ts.set(qn("w:val"), roles["table"])
        tblpr.insert(0, ts)
        look = tblpr.find(qn("w:tblLook"))
        if look is None:
            look = OxmlElement("w:tblLook")
            tblpr.append(look)
        look.set(qn("w:firstRow"), "1")
        look.set(qn("w:val"), "0020")
        # no cell borders or vertical alignment that override the style's;
        # no fixed row heights — a row is as tall as its text (2026-11-30)
        for tc_borders in list(tbl.iter(qn("w:tcBorders"))):
            tc_borders.getparent().remove(tc_borders)
        for va in list(tbl.iter(qn("w:vAlign"))):
            va.getparent().remove(va)
        for trh in list(tbl.iter(qn("w:trHeight"))):
            trh.getparent().remove(trh)
        # vertical centring directly on every cell: Word does not reliably
        # apply the table style's cell property (2026-11-30, Marijke)
        for tc in tbl.iter(qn("w:tc")):
            tcpr = tc.find(qn("w:tcPr"))
            if tcpr is None:
                tcpr = OxmlElement("w:tcPr")
                tc.insert(0, tcpr)
            va2 = OxmlElement("w:vAlign")
            va2.set(qn("w:val"), "center")
            tcpr.append(va2)
        # the table spans the text width with the manuscript's own column
        # proportions (2026-12-02, Marijke: "afbeelding 8.1 was beter") — a
        # numeric column first claims the width its longest value needs, so
        # the euro amounts stay on one line; fixed layout and matching cell
        # widths, so nothing runs past the right margin
        grid = tbl.find(qn("w:tblGrid"))
        cols = grid.findall(qn("w:gridCol")) if grid is not None else []
        width_rows = tbl.findall(qn("w:tr"))
        col_texts: dict[int, list[str]] = {}
        for wr in width_rows:
            for ci, tc in enumerate(wr.findall(qn("w:tc"))):
                cell = "".join(t.text or "" for t in tc.iter(qn("w:t"))).strip()
                col_texts.setdefault(ci, []).append(cell)
        num_cols = {
            ci
            for ci, vals in col_texts.items()
            if vals
            and sum(1 for v in vals[1:] if v and _NUMERIC_CELL.match(v))
            >= max(1, len([v for v in vals[1:] if v]))
            * layout["table"].get("numeric_column_share", 0.6)
        }
        if cols:
            orig_w = [max(1, int(c.get(qn("w:w")) or 0)) for c in cols]
            # ~100 twips per character at 9 pt plus cell margins
            min_w = {
                ci: min(
                    max(len(v) for v in col_texts.get(ci, [""])) * 100 + 450,
                    text_w_twips // 3,
                )
                for ci in num_cols
                if ci < len(cols)
            }
            rest = text_w_twips - sum(min_w.values())
            other = [ci for ci in range(len(cols)) if ci not in min_w]
            tot_other = sum(orig_w[ci] for ci in other) or 1
            if rest < text_w_twips // 4 or not other:
                total = sum(orig_w) or 1
                new_w = [text_w_twips * w // total for w in orig_w]
            else:
                new_w = [0] * len(cols)
                for ci in range(len(cols)):
                    new_w[ci] = min_w.get(ci, rest * orig_w[ci] // tot_other)
            for ci, c in enumerate(cols):
                c.set(qn("w:w"), str(new_w[ci]))
            for wr in width_rows:
                for ci, tc in enumerate(wr.findall(qn("w:tc"))):
                    if ci < len(new_w):
                        tcpr2 = tc.find(qn("w:tcPr"))
                        if tcpr2 is None:
                            tcpr2 = OxmlElement("w:tcPr")
                            tc.insert(0, tcpr2)
                        tcw = tcpr2.find(qn("w:tcW"))
                        if tcw is None:
                            tcw = OxmlElement("w:tcW")
                            tcpr2.append(tcw)
                        tcw.set(qn("w:w"), str(new_w[ci]))
                        tcw.set(qn("w:type"), "dxa")
            tw = tblpr.find(qn("w:tblW"))
            if tw is None:
                tw = OxmlElement("w:tblW")
                tblpr.append(tw)
            tw.set(qn("w:w"), str(text_w_twips))
            tw.set(qn("w:type"), "dxa")
            lay = tblpr.find(qn("w:tblLayout"))
            if lay is None:
                lay = OxmlElement("w:tblLayout")
                tblpr.append(lay)
            lay.set(qn("w:type"), "fixed")
            jc_t = tblpr.find(qn("w:jc"))
            if jc_t is None:
                jc_t = OxmlElement("w:jc")
                tblpr.append(jc_t)
            jc_t.set(qn("w:val"), "center")
        rows = tbl.findall(qn("w:tr"))
        for n, tr in enumerate(rows):
            trpr = tr.find(qn("w:trPr"))
            if trpr is None:
                trpr = OxmlElement("w:trPr")
                tr.insert(0, trpr)
            for old in trpr.findall(qn("w:cantSplit")) + trpr.findall(qn("w:tblHeader")):
                trpr.remove(old)
            trpr.append(OxmlElement("w:cantSplit"))
            if n == 0 and len(rows) > 1:
                trpr.append(OxmlElement("w:tblHeader"))
            for tc in tr.findall(qn("w:tc")):
                cell_ps = [cp2 for cp2 in tc.findall(qn("w:p"))]
                for cp2 in cell_ps:
                    if len(cell_ps) > 1 and _is_empty(cp2):
                        # an empty paragraph in a cell pushes the text off its
                        # vertical centre (2026-12-02, Marijke)
                        tc.remove(cp2)
                        cell_ps.remove(cp2)
            if n == 0 and len(rows) > 1:
                for r in tr.iter(qn("w:r")):
                    if r.find(qn("w:t")) is not None:
                        _bold(r, True)
                for cp in tr.iter(qn("w:p")):
                    t = norm("".join(x.text or "" for x in cp.iter(qn("w:t"))))
                    if t:
                        header_texts.add(t)
        for p in tbl.iter(qn("w:p")):
            _clean_paragraph(p)
            for r in p.iter(qn("w:r")):
                _clean_run(r, layout.get("language", "de-DE"))
            _set_style(p, doc, roles["table_text"])
        # after the cleaning: the whole table moves as one block when it fits
        # a page — in the e-book too since 2026-12-02 (the Word review shows
        # pages). A clearly page-filling table (the glossary) is exempt, so it
        # starts right under its title and flows; its rows still hold and the
        # header row repeats.
        if len(rows) <= 12:
            for tr in rows[:-1]:
                for rp in tr.iter(qn("w:p")):
                    Paragraph(rp, doc._body).paragraph_format.keep_with_next = True
        # numbers right-aligned by column, not by cell (2026-11-30): a column
        # that is mostly numeric aligns right as a whole, so "seit 2018" lines
        # up with the year ranges above it
        body_rows = rows[1:] if len(rows) > 1 else rows
        numeric: dict[int, list[bool]] = {}
        for tr in body_rows:
            for ci, tc in enumerate(tr.findall(qn("w:tc"))):
                cell = "".join(t.text or "" for t in tc.iter(qn("w:t"))).strip()
                if cell:
                    numeric.setdefault(ci, []).append(bool(_NUMERIC_CELL.match(cell)))
        share = layout["table"].get("numeric_column_share", 0.6)
        numeric_cols = {ci for ci, v in numeric.items() if sum(v) >= len(v) * share}
        for tr in rows:
            first = tr is rows[0] and len(rows) > 1
            for ci, tc in enumerate(tr.findall(qn("w:tc"))):
                if ci not in numeric_cols:
                    continue
                cell = "".join(t.text or "" for t in tc.iter(qn("w:t"))).strip()
                if first and not _NUMERIC_CELL.match(cell):
                    continue  # a real header title stays left; a headerless
                    # table's first value lines up with its column (2026-12-02)
                for p in tc.iter(qn("w:p")):
                    Paragraph(p, doc._body).paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    return header_texts


R_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"


def _manual_layout(doc: Any, items: list[dict[str, Any]]) -> int:
    """F13: a size or alignment the user set by hand on one paragraph and chose
    to keep "only here" (0.13). Matched by the paragraph's text."""
    if not items:
        return 0
    wanted = {str(i["text"]): i for i in items}
    done = 0
    for p in doc.element.body.iter(qn("w:p")):
        item = wanted.get(norm(_para_text(p)))
        if item is None:
            continue
        if item.get("size"):
            half = str(round(float(item["size"]) * 2))
            for r in p.iter(qn("w:r")):
                rp = ooxml.rpr(r)
                ooxml.child(rp, "w:sz", ooxml.RPR_ORDER, val=half)
                ooxml.child(rp, "w:szCs", ooxml.RPR_ORDER, val=half)
        if "alignment" in item:
            pp = ooxml.ppr(p)
            ooxml.remove_children(pp, "w:jc")
            if item["alignment"]:
                ooxml.child(pp, "w:jc", ooxml.PPR_ORDER, val=str(item["alignment"]))
        done += 1
    return done


def _swap_images(doc: Any, swaps: dict[str, Path]) -> dict[str, str]:
    """F7: images the client delivered go in at the same place and width; the
    height follows the new file's shape. Returns original → new sha256."""
    import hashlib

    from PIL import Image

    done: dict[str, str] = {}
    new_rid: dict[str, str] = {}
    old_rids: set[str] = set()
    for blip in list(doc.element.body.iter(f"{{{A}}}blip")):
        rid = blip.get(R_EMBED)
        if not rid or rid not in doc.part.rels:
            continue
        sha = hashlib.sha256(doc.part.rels[rid].target_part.blob).hexdigest()
        if sha not in swaps:
            continue
        path = swaps[sha]
        if sha not in new_rid:
            new_rid[sha], _image = doc.part.get_or_add_image(str(path))
            done[sha] = hashlib.sha256(path.read_bytes()).hexdigest()
        blip.set(R_EMBED, new_rid[sha])
        old_rids.add(rid)
        with Image.open(path) as im:
            w, h = im.size
        drawing = next(a for a in blip.iterancestors() if a.tag == qn("w:drawing"))
        ext = drawing.find(f".//{{{WP}}}extent")
        if ext is not None and w:
            cy = str(int(int(ext.get("cx") or 0) * h / w))
            ext.set("cy", cy)
            for a_ext in drawing.iter(f"{{{A}}}ext"):
                if a_ext.getparent().tag == f"{{{A}}}xfrm":
                    a_ext.set("cy", cy)
        for crop in list(drawing.iter(f"{{{A}}}srcRect")):
            crop.getparent().remove(crop)  # the old picture's crop is not the new one's
    for rid in old_rids:
        doc.part.drop_rel(rid)
    return done


def _fit_images(doc: Any, layout: dict[str, Any], mode: str) -> None:
    pg = layout["page"]
    text_w = Cm(pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"])
    for ext in doc.element.body.iter(f"{{{WP}}}extent"):
        cx, cy = int(ext.get("cx") or 0), int(ext.get("cy") or 0)
        if cx > text_w and cx:
            ncx, ncy = int(text_w), int(cy * text_w / cx)
            ext.set("cx", str(ncx))
            ext.set("cy", str(ncy))
            holder = ext.getparent()
            for a_ext in holder.iter(f"{{{A}}}ext"):
                if a_ext.get("cx") and a_ext.getparent().tag == f"{{{A}}}xfrm":
                    a_ext.set("cx", str(ncx))
                    a_ext.set("cy", str(ncy))


def _settings(doc: Any, mode: str) -> None:
    s = doc.settings.element
    for tag in (
        "w:mirrorMargins",
        "w:evenAndOddHeaders",
        "w:autoHyphenation",
        "w:updateFields",
        "w:doNotAutoCompressPictures",
        "w:embedTrueTypeFonts",
    ):
        for old in s.findall(qn(tag)):
            s.remove(old)
    if mode != "ebook":
        s.append(OxmlElement("w:mirrorMargins"))
        s.append(OxmlElement("w:evenAndOddHeaders"))
        s.append(OxmlElement("w:embedTrueTypeFonts"))
    ah = OxmlElement("w:autoHyphenation")
    s.append(ah)
    uf = OxmlElement("w:updateFields")
    uf.set(qn("w:val"), "true")
    s.append(uf)
    s.append(OxmlElement("w:doNotAutoCompressPictures"))
    compat = s.find(qn("w:compat"))
    if compat is None:
        compat = OxmlElement("w:compat")
        s.append(compat)
    for cs in compat.findall(qn("w:compatSetting")):
        if cs.get(qn("w:name")) == "compatibilityMode":
            compat.remove(cs)
    cs = OxmlElement("w:compatSetting")
    cs.set(qn("w:name"), "compatibilityMode")
    cs.set(qn("w:uri"), "http://schemas.microsoft.com/office/word")
    cs.set(qn("w:val"), "15")
    compat.append(cs)
    ooxml.sort_children(s, ooxml.SETTINGS_ORDER)


def _page_setup(section: Any, layout: dict[str, Any], mode: str) -> None:
    pg = layout["page"]
    section.page_width = Cm(pg["trim_cm"][0])
    section.page_height = Cm(pg["trim_cm"][1])
    m = pg["margins_cm"]
    if mode == "ebook":
        # no mirrored margins; the same text width as print, so images fit alike
        side = (m["inside"] + m["outside"]) / 2
        section.left_margin = section.right_margin = Cm(side)
        section.top_margin = section.bottom_margin = Cm((m["top"] + m["bottom"]) / 2)
    else:
        section.left_margin = Cm(m["inside"])
        section.right_margin = Cm(m["outside"])
        section.top_margin = Cm(m["top"])
        section.bottom_margin = Cm(m["bottom"])
    section.gutter = Emu(0)
    section.header_distance = Cm(0.6)
    section.footer_distance = Cm(0.6)


def paperback_setup(docx: Path, layout: dict[str, Any]) -> None:
    """The paperback is the reviewed e-book with mirrored print margins
    plus the centred page numbers (2026-12-05, Marijke): the e-book itself
    carries none, the pages mirror for the binding and Word embeds the
    fonts on save."""
    from docx import Document as _Document

    doc = _Document(str(docx))
    m = layout["page"]["margins_cm"]
    for s2 in doc.sections:
        s2.left_margin = Cm(m["inside"])
        s2.right_margin = Cm(m["outside"])
        s2.top_margin = Cm(m["top"])
        s2.bottom_margin = Cm(m["bottom"])
    main = doc.sections[-1]
    main.footer.is_linked_to_previous = False
    _page_number_footer(main.footer, WD_ALIGN_PARAGRAPH.CENTER, "Footer")
    st = doc.settings.element
    for tag in ("w:mirrorMargins", "w:embedTrueTypeFonts"):
        if st.find(qn(tag)) is None:
            st.append(OxmlElement(tag))
    ooxml.sort_children(st, ooxml.SETTINGS_ORDER)
    doc.save(str(docx))


def _page_number_footer(footer: Any, align: Any, style: str) -> None:
    """The footer holds only our page number: the original's own page-number
    blocks (content controls, frames, tables) go, or the number shows twice.
    Text in the original's footers is checked separately (1.11)."""
    ftr = footer._element
    for el in list(ftr):
        if el.tag in (qn("w:p"), qn("w:tbl"), qn("w:sdt")):
            ftr.remove(el)
    p = footer.add_paragraph(style=style)
    p.alignment = align
    for el in ooxml.field_runs("PAGE", "1"):
        p._p.append(el)


def _bookmark_id(doc: Any) -> int:
    ids = [int(b.get(qn("w:id")) or 0) for b in doc.element.body.iter(qn("w:bookmarkStart"))]
    return max(ids, default=0) + 1


def _toc_paragraphs(
    doc: Any,
    instr: str,
    entries: list[tuple[str, str, str]],
    pages: dict[str, int],
    numbers: bool = True,
) -> list[Any]:
    """The field and a pre-filled result: (style, text, bookmark) per entry.

    The result is what LibreOffice and Word show until the field is updated;
    Word updates it on opening (updateFields)."""
    if not entries:
        entries = [("toc 1", "—", "")]
    out = []
    for n, (style, text, mark) in enumerate(entries):
        p = OxmlElement("w:p")
        _set_style(p, doc, style)
        if n == 0:
            p.append(ooxml.fld_char("begin"))
            p.append(ooxml.instr_run(instr))
            p.append(ooxml.fld_char("separate"))
        holder = p
        if mark:
            h = OxmlElement("w:hyperlink")
            h.set(qn("w:anchor"), mark)
            h.set(qn("w:history"), "1")
            p.append(h)
            holder = h
        holder.append(ooxml.run(text))
        if numbers:
            tab_run = OxmlElement("w:r")
            tab_run.append(OxmlElement("w:tab"))
            holder.append(tab_run)
            holder.append(ooxml.run(str(pages.get(mark, "")) if mark else ""))
        if n == len(entries) - 2:
            # the last entry never sits alone on a page (2026-12-02, Marijke)
            ooxml.child(ooxml.ppr(p), "w:keepNext", ooxml.PPR_ORDER)
        if n == len(entries) - 1:
            p.append(ooxml.fld_char("end"))
        out.append(p)
    return out


def _gen_title(doc: Any, text: str, roles: dict[str, str]) -> Any:
    p = OxmlElement("w:p")
    _set_style(p, doc, roles["gen_title"])
    p.append(ooxml.run(text))
    return p


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def _prev_para(el: Any) -> Any | None:
    q = el.getprevious()
    while q is not None and q.tag != qn("w:p"):
        q = q.getprevious()
    return q


def _item_attr_tail(p: Any, attr_max: int) -> str:
    """The last line of a quote list item when it reads as an attribution."""
    parts = _para_text(p).split("\n")
    tail = norm(parts[-1]) if len(parts) >= 2 else ""
    has_quote = any(
        r.find(f"{qn('w:rPr')}/{qn('w:i')}") is not None
        for r in p.findall(qn("w:r"))
        if r.find(qn("w:t")) is not None
    )
    if (
        has_quote
        and 0 < len(tail) <= attr_max
        and not tail.rstrip('\u201c\u201d"\u00bb\u00ab').endswith((".", "!", "?", ":", "\u2026"))
    ):
        return tail
    return ""


def _split_attr_tail_of_item(p: Any, doc: Any, attr_max: int, changes: Counter[str]) -> Any | None:
    """The Marc Thiery source: a trailing attribution line inside a quote list
    item steps out of the list — its own paragraph at the margin (2026-12-02).
    Runs late (after every idx-based pass), so positions stay honest."""
    if not _item_attr_tail(p, attr_max):
        return None
    tail_p = _split_tail(p, doc)
    if tail_p is not None:
        changes["0.5"] += 1
        changes["0.20"] += 1 if _strip_edge_spaces(p) else 0
        changes["0.14"] += _strip_edge_breaks(p)
        changes["0.20"] += 1 if _strip_edge_spaces(tail_p) else 0
    return tail_p


def _run_ranges(p: Any) -> list[tuple[Any, int, int]]:
    """Text-bearing runs with their character range, counted like _para_text."""
    out = []
    pos = 0
    for r in p.iter(qn("w:r")):
        if r.getparent().tag == qn("w:del") or any(
            a.tag == qn("w:txbxContent") for a in r.iterancestors()
        ):
            continue
        length = 0
        for c in r:
            tag = ooxml._local(c)
            if tag == "t":
                length += len(c.text or "")
            elif (
                tag in ("br", "cr") and c.get(qn("w:type")) not in ("page", "column")
            ) or tag == "tab":
                length += 1
        if length:
            out.append((r, pos, pos + length))
        pos += length
    return out


def _italicize_quotes(
    doc: Any,
    roles: dict[str, str],
    sources_items: set[Any],
    changes: Counter[str],
    quote_italics: set[str],
) -> None:
    """Citations in quotation marks are always italic (0.23, 2026-12-04, the
    author's wish): every \u201e...\u201c span of citation length, also when the
    sentence continues after the closing quote. Terms, titles and source
    entries stay as they are."""
    allowed = {roles["body"], roles["list"]}
    for p in doc.element.body.iterchildren():
        if p.tag != qn("w:p") or p in sources_items:
            continue
        if _style_name(p, doc) not in allowed:
            continue
        spans = quote_spans(_para_text(p))
        if not spans:
            continue
        changed = False
        aborted = False
        for i, j in spans:
            # align run boundaries to the span (at most two splits)
            for _ in range(4):
                straddle = next(
                    (
                        (r, start)
                        for r, start, end in _run_ranges(p)
                        if start < i < end or start < j < end
                    ),
                    None,
                )
                if straddle is None:
                    break
                r, start = straddle
                if not ooxml.plain_text_run(r):
                    aborted = True
                    break
                off = (i - start) if start < i else (j - start)
                ooxml.split_run(r, off)
            if aborted:
                break
            for r, start, end in _run_ranges(p):
                if start >= i and end <= j:
                    rp = r.find(qn("w:rPr"))
                    if rp is None:
                        rp = OxmlElement("w:rPr")
                        r.insert(0, rp)
                    for tag in ("w:i", "w:iCs"):
                        el2 = rp.find(qn(tag))
                        if el2 is None:
                            el2 = OxmlElement(tag)
                            rp.append(el2)
                            changed = True
                        elif el2.get(qn("w:val")) in ("0", "false"):
                            el2.attrib.pop(qn("w:val"))
                            changed = True
        if aborted:
            continue
        if changed:
            changes["0.23"] += 1
        quote_italics.add(norm(_para_text(p)))


def _link_references(
    doc: Any,
    result: FormatResult,
    fig_labels: list[str],
) -> None:
    """A chapter or figure reference in the running text ("siehe Kapitel 6.2",
    "in Abbildung 3.8") becomes a link to the heading's or caption's own
    bookmark (0.24, 2026-12-04) — the text itself does not change."""
    num_to_mark: dict[str, str] = {}
    for _lvl, text, mark in result.toc_entries:
        m = re.match(r"(\d+(?:\.\d+)*)", text)
        if m:
            num_to_mark.setdefault(m.group(1), mark)
    fig_to_mark: dict[str, str] = {}
    words = "|".join(re.escape(w) for w in fig_labels) or "Abbildung"
    for text, mark in result.figure_entries:
        m = re.match(rf"(?:{words})\s+(\d+\.\d+)", text)
        if m:
            fig_to_mark.setdefault(m.group(1), mark)
    rx_kap = re.compile(r"Kapitel\s+(\d+(?:\.\d+)*)")
    rx_fig = re.compile(rf"(?:{words})\s+(\d+\.\d+)")
    for p in list(doc.element.body.iterchildren()):
        if p.tag != qn("w:p"):
            continue
        name = _style_name(p, doc)
        if name.startswith(("Heading", "toc", "Caption", "BS")) or name.lower().startswith(
            ("überschrift", "tableoffigures")
        ):
            continue
        t = _para_text(p)
        hits: list[tuple[int, int, str]] = []
        for m in rx_kap.finditer(t):
            mk = num_to_mark.get(m.group(1))
            if mk:
                hits.append((m.start(), m.end(), mk))
        for m in rx_fig.finditer(t):
            if m.start() == 0:
                continue  # a caption line names itself
            mk = fig_to_mark.get(m.group(1))
            if mk:
                hits.append((m.start(), m.end(), mk))
        for i, j, mark in sorted(hits, reverse=True):
            # align run boundaries (at most two splits), newest-first so the
            # earlier offsets stay valid
            aborted = False
            for _ in range(4):
                straddle = next(
                    (
                        (r, start)
                        for r, start, end in _run_ranges(p)
                        if start < i < end or start < j < end
                    ),
                    None,
                )
                if straddle is None:
                    break
                r, start = straddle
                if not ooxml.plain_text_run(r):
                    aborted = True
                    break
                ooxml.split_run(r, (i - start) if start < i else (j - start))
            if aborted:
                continue
            covered = [r for r, start, end in _run_ranges(p) if start >= i and end <= j]
            if not covered:
                continue
            if any(r.getparent().tag == qn("w:hyperlink") for r in covered):
                continue  # already linked (a re-run)
            link = OxmlElement("w:hyperlink")
            link.set(qn("w:anchor"), mark)
            link.set(qn("w:history"), "1")
            covered[0].addprevious(link)
            for r in covered:
                link.append(r)
            result.changes["0.24"] += 1


def _resolve_linked_images(doc: Any, changes: Counter[str]) -> None:
    """An INCLUDEPICTURE field links an image to a path on the author's own
    computer; Word keeps a cached copy in the file. The cached image becomes a
    normal embedded image and the field goes (0.22, 2026-12-04) — the picture
    is the book's own from here on."""
    for p in list(doc.element.body.iter(qn("w:p"))):
        runs = list(p.iter(qn("w:r")))
        instr = "".join(i.text or "" for r in runs for i in r.findall(qn("w:instrText")))
        if "INCLUDEPICTURE" not in instr:
            continue
        depth = 0
        removed = False
        for r in runs:
            fc = r.find(qn("w:fldChar"))
            it = r.find(qn("w:instrText"))
            kind = fc.get(qn("w:fldCharType")) if fc is not None else None
            if kind == "begin":
                depth += 1
            drop = (
                fc is not None or (it is not None and "INCLUDEPICTURE" in (it.text or ""))
            ) and r.find(f".//{qn('w:drawing')}") is None
            if drop:
                r.getparent().remove(r)
                removed = True
            if kind == "end":
                depth -= 1
        if removed:
            changes["0.22"] += 1


def _newlines_to_breaks(doc: Any) -> None:
    """A literal newline character inside a text run (a paste artefact) is a
    line break in every reader; it becomes a real <w:br/>, so every pass sees
    the same thing on a re-run (2026-12-02)."""
    xml_space = "{http://www.w3.org/XML/1998/namespace}space"
    for t in list(doc.element.body.iter(qn("w:t"))):
        if not (t.text and "\n" in t.text):
            continue
        run = t.getparent()
        pos = list(run).index(t)
        parts = t.text.split("\n")
        new_elems: list[Any] = []
        for i, part in enumerate(parts):
            if i:
                new_elems.append(OxmlElement("w:br"))
            if part:
                nt = OxmlElement("w:t")
                nt.text = part
                if part != part.strip():
                    nt.set(xml_space, "preserve")
                new_elems.append(nt)
        run.remove(t)
        for e in reversed(new_elems):
            run.insert(pos, e)


def format_book(
    original: Path,
    out: Path,
    st: Structure,
    layout: dict[str, Any],
    mode: str = "print",
    *,
    body: tuple[float, float] | None = None,
    removed_links: set[str] | None = None,
    pages: dict[str, int] | None = None,
    toc_numbers: bool = True,
    swaps: dict[str, Path] | None = None,
) -> FormatResult:
    """Restyle a copy of `original` into `out` for `mode` ('print' or 'ebook').

    `pages` maps bookmarks to page numbers from a rendering, to pre-fill the
    table of contents and lists; `body` overrides the body size / line for the
    sample-page variants."""
    doc = Document(str(original))
    ebook = mode == "ebook"
    early_changes: Counter[str] = Counter()
    _resolve_linked_images(doc, early_changes)
    lang = layout.get("language", "de-DE")
    roles = setup_styles(doc, layout, mode, body)
    labels = layout["labels"].get(lang.split("-")[0].lower()) or layout["labels"]["de"]
    removed_links = removed_links or set()
    pages = pages or {}
    children = list(doc.element.body.iterchildren())
    heads = {h.idx: h for h in st.headings}
    caps = {c.idx: c for c in st.captions}
    first = st.first_chapter if st.first_chapter is not None else 0
    attr_max = int(layout.get("quote", {}).get("attribution_max_chars", 120))
    toc = set(st.toc_entries)
    lead_idx = set(st.lead_ins)
    prev_was_lead = False
    title_lines = set(st.title_lines)
    result = FormatResult(out, [], set(), [])
    sources_items: set[Any] = set()
    result.changes.update(early_changes)
    # the automatic contents goes as deep as the author's typed contents did:
    # x.y.z entries there mean the third level belongs in it (2026-12-02)
    typed_texts = [
        norm(_para_text(children[i]))
        for i in st.toc_entries
        if i < len(children) and children[i].tag == qn("w:p")
    ]
    # match on the leading number and take the real heading's level, so a
    # worded-differently entry still counts and a re-run (whose "typed"
    # contents is our own generated one) stays at the same depth
    _num = re.compile(r"^(\d+(?:\.\d+)*)")
    level_by_number: dict[str, int] = {}
    for h3 in st.headings:
        m3 = _num.match(h3.text)
        if m3:
            level_by_number.setdefault(m3.group(1), h3.level)
    result.toc_depth = 2
    for t in typed_texts:
        m3 = _num.match(t)
        if m3 and m3.group(1).count(".") >= 2 and level_by_number.get(m3.group(1)) == 3:
            result.toc_depth = 3
            break
    sources_section = False
    source_words = {norm(w).lower().rstrip(":") for w in labels.get("sources", [])}
    chapter_no: str | None = None
    seq: dict[str, int] = {"figure": 0, "table": 0}
    fielded: set[str] = set()  # sequences that already have a field in this chapter
    # our own bookmarks from an earlier run are disposable too: removing them
    # keeps the numbering deterministic when a formatted book is re-formatted
    our_ids = set()
    for bm in list(doc.element.body.iter(qn("w:bookmarkStart"))):
        if str(bm.get(qn("w:name"))).startswith(("_Toc_bs_", "_Fig_bs_")):
            our_ids.add(bm.get(qn("w:id")))
            bm.getparent().remove(bm)
    for bm in list(doc.element.body.iter(qn("w:bookmarkEnd"))):
        if bm.get(qn("w:id")) in our_ids:
            bm.getparent().remove(bm)
    bid = _bookmark_id(doc)
    front_started = False
    after_front_title = False
    toc_anchor = None
    prev_quote = None  # the italic paragraph a coloured attribution may follow
    leading_spaced: list[Any] = []  # paragraphs that began with a stray space

    for idx, el in enumerate(children):
        if el.tag == qn("w:tbl"):
            continue
        if el.tag != qn("w:p"):
            continue
        text = norm(_para_text(el))
        result.changes["0.6"] += _remove_page_breaks(el)
        if _style_name(el, doc) in ("BS Gen Register Title", "table of figures"):
            # our own generated lists from an earlier run: disposable — they
            # are regenerated, so re-formatting a formatted book stays stable
            el.getparent().remove(el)
            continue
        if idx in toc:
            if text:
                result.removed_paragraphs.append(text)
                result.changes["0.11"] += 1
            el.getparent().remove(el)
            continue
        if _is_empty(el):
            front_end = st.toc_title if st.toc_title is not None else first
            italic = any(i.get(qn("w:val")) not in ("0", "false") for i in el.iter(qn("w:i")))
            nxt = el.getnext()
            while nxt is not None and nxt.tag != qn("w:p"):
                nxt = nxt.getnext()
            before_attribution = nxt is not None and _is_attribution(nxt, attr_max)
            j = idx + 1
            while j < len(children) and children[j].tag != qn("w:p"):
                j += 1
            before_heading = j in heads
            if idx < front_end or (italic and not before_attribution and not before_heading):
                # the front matter (title page, imprint, dedication) keeps its
                # blank-line layout, and so do italic blocks such as the
                # fictional letters — their blank lines are display, not
                # spacing the styles replace (2026-11-30). A blank right above
                # a quote's attribution or a heading goes: the name binds to
                # its quote, and a heading brings its own space.
                continue
            el.getparent().remove(el)
            result.changes["0.3"] += 1
            continue
        result.changes["0.14"] += _strip_edge_breaks(el)
        stripped = _strip_edge_spaces(el)
        result.changes["0.20"] += stripped & 1
        if stripped & 2:
            leading_spaced.append(el)
        if idx == st.toc_title:
            after_front_title = False
            _clean_paragraph(el)
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang)
            _set_style(el, doc, roles["register_title"])
            toc_anchor = el
            result.styled.add(text)
            continue
        h = heads.get(idx)
        if h is not None:
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang)
            _clean_paragraph(el)
            if idx < first:
                _set_style(el, doc, roles["front_title"])
                result.styled.add(text)
                after_front_title = True
                continue
            prev_quote = None
            if text.endswith(":"):
                # a trailing colon on a heading is removed, in the book and so
                # in its table of contents (0.21; 2026-11-30, Marijke) — the
                # checker is told, and the report lists it on page 1
                for t_el in reversed([t for t in el.iter(qn("w:t")) if t.text]):
                    stripped = t_el.text.rstrip()
                    if stripped.endswith(":"):
                        t_el.text = stripped[:-1]
                        result.colon_headings.add(text)
                        result.changes["0.21"] += 1
                        text = norm(_para_text(el))
                        break
                    if stripped:
                        break
            style = {"chapter": "h1", "part": "h1", "subchapter": "h2", "subheading": "h3"}[h.kind]
            _set_style(el, doc, roles[style])
            level = {"h1": 1, "h2": 2, "h3": 3}[style]
            result.headings.append((level, text))
            result.styled.add(text)
            if level == 1 and not ebook:
                # print only: in the e-book a chapter starts at the top of its
                # page — the fixed spacer read as stray blank lines (2026-11-30)
                spacer = OxmlElement("w:p")
                _set_style(spacer, doc, roles["spacer"])
                el.addprevious(spacer)
            if level == 1:
                m = re.match(r"^(\d+)\.", text)
                chapter_no = m.group(1) if m else None
                seq = {"figure": 0, "table": 0}
                fielded = set()
                sources_section = text.lower().rstrip(":") in source_words
            if level == 2 and layout["subchapter"].get("hanging_indent") and not ebook:
                m = _NUMBERED.match(text)
                if m and _number_to_tab(el):
                    _hanging(el, m.group(1), layout["subchapter"]["size_pt"])
                    result.number_tabs.add(text)
            if level <= result.toc_depth:
                mark = f"_Toc_bs_{bid}"
                ooxml.bookmark(el, mark, bid)
                bid += 1
                result.toc_entries.append((level, text, mark))
            continue
        c = caps.get(idx)
        if c is not None:
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang)
            _clean_paragraph(el)
            result.changes["0.16"] += _split_leading_image(el, doc, roles["figure"])
            _set_style(el, doc, roles["caption"])
            result.styled.add(text)
            if c.number:
                seq[c.kind] += 1
            seq_name = (
                (labels.get("figure") or ["Abbildung"])[0].rstrip(".")
                if c.kind == "figure"
                else (labels.get("table") or ["Tabelle"])[0].rstrip(".")
            )
            label_words = labels.get(c.kind, [])
            expected = str(seq[c.kind]) if c.number else ""
            if _caption(
                el,
                doc,
                label_words,
                seq_name,
                expected,
                chapter_no if c.number else None,
                result.caption_conflicts,
                seq_name not in fielded,
            ):
                result.captions_numbered += 1
                fielded.add(seq_name)
            src = _split_source(el, doc, roles["caption_source"])
            if src is not None:
                result.changes["0.16"] += 1
                # the split exposes the caption's true text edge: trim it now,
                # or the second run (no break left) trims what the first kept
                result.changes["0.20"] += 1 if _strip_edge_spaces(el) else 0
                text = norm(_para_text(el))
                result.styled.add(text)
                result.split_sources.add(norm(_para_text(src)))
            if src is not None or (idx + 1) in st.source_lines:
                # a source line belongs to its image: the caption keeps with it
                # (never split across pages) and sits tight above it
                fmt = Paragraph(el, doc._body).paragraph_format
                fmt.keep_with_next = True
                fmt.space_after = Pt(layout["caption"].get("source_gap_pt", 2))
            if c.number:
                mark = f"_Fig_bs_{bid}"
                ooxml.bookmark(el, mark, bid)
                bid += 1
                (result.figure_entries if c.kind == "figure" else result.table_entries).append(
                    (text, mark)
                )
            continue
        if idx in st.source_lines:
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang)
            was_split = _style_name(el, doc) == SPLIT_SOURCE_STYLE
            _clean_paragraph(el)
            # a source split off its caption on an earlier run keeps that
            # style (same look; it tells the checker its history)
            _set_style(el, doc, SPLIT_SOURCE_STYLE if was_split else roles["source"])
            continue
        if el.find(f".//{qn('w:drawing')}") is not None and not text:
            # a paragraph holding only images; an image inside running text
            # stays in its body-text paragraph
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang)
            _clean_paragraph(el)
            _set_style(el, doc, roles["figure"])
            continue
        if idx < first:
            # front matter: title page keeps its sizes; the rest is the imprint
            keep_size = idx in title_lines
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang, keep_size=keep_size)
            if idx in title_lines:
                # large type on the title page: line spacing follows the size
                sp = ooxml.child(ooxml.ppr(el), "w:spacing", ooxml.PPR_ORDER)
                sp.set(qn("w:line"), "240")
                sp.set(qn("w:lineRule"), "auto")
                continue
            _clean_paragraph(el, keep=("jc",))
            if after_front_title:
                _set_style(el, doc, roles["front_text"])
                continue
            _set_style(el, doc, roles["imprint"])
            if not front_started:
                Paragraph(el, doc._body).paragraph_format.page_break_before = True
                front_started = True
            continue
        # body text and lists; the manuscript's own indents stay (2026-11-30):
        # they carry display layout such as the arrow lines under list items
        for r in el.iter(qn("w:r")):
            _clean_run(r, lang)
        result.changes["0.26"] += _join_soft_breaks(el)
        list_item = _keep_list_numbering(el, doc)
        if list_item:
            left_tw = str(round(layout["list"]["indent_cm"] * 566.93))
            hang_tw = str(round(layout["list"].get("hanging_cm", 0.63) * 566.93))
            ind_el = ooxml.child(ooxml.ppr(el), "w:ind", ooxml.PPR_ORDER)
            for a in list(ind_el.attrib):
                del ind_el.attrib[a]
            ind_el.set(qn("w:left"), left_tw)
            ind_el.set(qn("w:hanging"), hang_tw)
            # the bullet renders in the paragraph mark's colour; a manuscript
            # that typed coloured text into an item leaves a coloured bullet
            # behind (2026-12-02, Marijke) — the mark loses its colour
            ppr_mark = el.find(qn("w:pPr"))
            rpr_mark = ppr_mark.find(qn("w:rPr")) if ppr_mark is not None else None
            if rpr_mark is not None:
                for ce in rpr_mark.findall(qn("w:color")):
                    rpr_mark.remove(ce)
        _clean_paragraph(el, keep=("ind",))
        if list_item:
            # a list item never splits across a page: the bracketed tail of
            # the Kundenbindung item landed alone on the next page (2026-12-04)
            ooxml.child(ooxml.ppr(el), "w:keepLines", ooxml.PPR_ORDER)
        if idx in lead_idx:
            # a bold one-line tussenkopje: air above, bound to its section,
            # always at the margin; a follow-up lead-in line sits at normal
            # line distance under the first (2026-12-02)
            for r in el.iter(qn("w:r")):
                _clean_run(r, lang)
            _clean_paragraph(el)
            _set_style(el, doc, roles["lead_in"])
            if prev_was_lead:
                Paragraph(el, doc._body).paragraph_format.space_before = Pt(0)
            prev_was_lead = True
            prev_quote = None
            continue
        prev_was_lead = False
        if sources_section and not list_item:
            t_src = norm(_para_text(el))
            if t_src.endswith(":") and len(t_src) <= 100:
                # a lead-in line inside the sources ("Bücher über …:") reads
                # at body size, not as a source entry (2026-12-02, Marijke)
                _set_style(el, doc, roles["body"])
            else:
                _set_style(el, doc, roles["sources"])
        elif list_item or _style_name(el, doc) == "List Paragraph":
            _set_style(el, doc, roles["list"])
            if sources_section:
                sources_items.add(el)
        else:
            _set_style(el, doc, roles["body"])
        if prev_quote is not None and (
            _is_attribution(el, attr_max) or _attr_after_quote(prev_quote, el, attr_max)
        ):
            # the coloured name under a quote belongs to the quote — italic or
            # not (some quotes in a manuscript are plain): no gap above it,
            # and quote and name stay on one page (2026-11-30)
            sp = ooxml.child(ooxml.ppr(prev_quote), "w:spacing", ooxml.PPR_ORDER)
            sp.set(qn("w:after"), "0")
            ooxml.child(ooxml.ppr(prev_quote), "w:keepNext", ooxml.PPR_ORDER)
        prev_quote = el if not _is_attribution(el, attr_max) else None

    _italicize_quotes(doc, roles, sources_items, result.changes, result.quote_italics)

    # the manuscript sometimes breaks one sentence over two paragraphs (a
    # paste artefact): the first part ends without punctuation and the second
    # starts lowercase. Visually they become one again — line distance, same
    # page — while the text itself stays untouched (2026-11-30, Marijke)
    plain_ps = [
        e
        for e in doc.element.body.iterchildren()
        if e.tag == qn("w:p")
        and (
            e.find(f"{qn('w:pPr')}/{qn('w:pStyle')}") is None
            or _style_name(e, doc) == roles["body"]
        )
    ]
    for n, sp_p in enumerate(plain_ps[:-1]):
        a_txt = norm(_para_text(sp_p))
        b_txt = norm(_para_text(plain_ps[n + 1]))
        if not a_txt or not b_txt:
            continue
        if a_txt.endswith(TERMINAL) or not b_txt[0].islower():
            continue
        if plain_ps[n + 1].getprevious() is not sp_p:
            continue  # only directly adjacent paragraphs
        fmt_a = Paragraph(sp_p, doc._body).paragraph_format
        fmt_a.space_after = Pt(0)
        fmt_a.keep_with_next = True

    # blank lines that end up right above a page break can only render as a
    # blank page: in the manuscript they filled ITS page size (A4), not ours.
    # They go, wherever the following paragraph starts a new page (2026-11-30)
    breakers = {"BS Front Title", "BS Register Title", "BS Gen Register Title", "BS Gen Spacer"}
    if ebook:
        breakers.add("Heading 1")
    body_all = list(doc.element.body.iterchildren())
    for n, bp in enumerate(body_all):
        if bp.tag != qn("w:p"):
            continue
        starts_page = _style_name(bp, doc) in breakers or (
            bp.find(f"{qn('w:pPr')}/{qn('w:pageBreakBefore')}") is not None
        )
        if not starts_page:
            continue
        j = n - 1
        while (
            j >= 0
            and body_all[j].tag == qn("w:p")
            and _is_empty(body_all[j])
            and body_all[j].find(f"{qn('w:pPr')}/{qn('w:pStyle')}") is None
        ):
            doc.element.body.remove(body_all[j])
            result.changes["0.3"] += 1
            j -= 1

    # a list reads like lines in a paragraph (2026-11-30, Marijke): the intro
    # line sits at line distance above the first item, the items — and their
    # indented follow-up lines, such as "→ …" — are at line distance, and
    # after the last line of the list the normal paragraph distance returns
    # empty paragraphs are invisible to the list pass: they disappear later
    # anyway, and one hiding after an arrow line stole the list's end spacing
    # (2026-12-02, "→ Keine feste Laufzeit")
    body_ps0 = [
        e for e in doc.element.body.iterchildren() if e.tag == qn("w:p") and not _is_empty(e)
    ]

    def _indented(p: Any) -> bool:
        pr = p.find(qn("w:pPr"))
        ind = pr.find(qn("w:ind")) if pr is not None else None
        return ind is not None and bool(ind.get(qn("w:left")) or ind.get(qn("w:firstLine")))

    multiline_chars = int(layout["list"].get("multiline_chars", 100))

    def _sentence_like(p: Any) -> bool:
        # its own sentence, not a list follow-up: ends in terminal punctuation
        # and is long, or starts with a capital (an arrow line starts with a
        # symbol and stays a follow-up) — 2026-12-02, "Wenn die Marge steigt"
        t = norm(_para_text(p))
        if not t.rstrip('\u201c\u201d"\u00bb\u00ab').endswith(TERMINAL):
            return False
        return len(t) > multiline_chars or t[:1].isupper()

    def _is_list_item_el(e: Any) -> bool:
        # by numbering or by style name — German Word names it "Listenabsatz"
        # (2026-12-04, the author's reconciled file)
        return e.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is not None or _style_name(
            e, doc
        ).startswith(("List", "Listenabsatz"))

    listish: list[bool] = []
    for n, p in enumerate(body_ps0):
        # a stray small indent on a normal paragraph (a manuscript artefact)
        # does not make it a follow-up line: a long sentence that closes with
        # a full stop is its own paragraph and ends the list (2026-12-02)
        listish.append(
            _is_list_item_el(p)
            or (n > 0 and listish[n - 1] and _indented(p) and not _sentence_like(p))
        )
        sandwiched = (
            n > 0 and listish[n - 1] and n + 1 < len(body_ps0) and _is_list_item_el(body_ps0[n + 1])
        )
        if (
            n > 0
            and listish[n - 1]
            and not listish[n]
            and _indented(p)
            and _sentence_like(p)
            and not sandwiched
        ):
            # and that stray indent itself goes: the paragraph after the list
            # starts at the margin like every other paragraph (2026-12-02).
            # A paragraph BETWEEN two items keeps its indent: it is the item's
            # own explanation (2026-12-04, Kristiaan's p. 57)
            pr0 = p.find(qn("w:pPr"))
            ind0 = pr0.find(qn("w:ind")) if pr0 is not None else None
            if ind0 is not None:
                pr0.remove(ind0)

    def _multiline(n: int) -> bool:
        p0 = body_ps0[n]
        n_breaks = sum(
            1 for b in p0.iter(qn("w:br")) if b.get(qn("w:type")) in (None, "textWrapping")
        )
        if ebook and _item_attr_tail(p0, attr_max):
            # the trailing attribution line splits out later; the break that
            # carries it does not make the item multi-line (2026-12-02)
            n_breaks -= 1
        has_break = n_breaks > 0
        # a follow-up line is indented and has no bullet of its own — a real
        # list item is never one (the manuscript may carry a stray indent)
        nxt = body_ps0[n + 1] if n + 1 < len(body_ps0) else None
        follows = (
            nxt is not None and listish[n + 1] and _indented(nxt) and not _is_list_item_el(nxt)
        )
        # an item whose text runs over one printed line reads as a paragraph
        long_item = len(norm(_para_text(p0))) > multiline_chars
        return has_break or follows or long_item

    n = 0
    while n < len(body_ps0):
        if not listish[n]:
            n += 1
            continue
        end = n
        while end + 1 < len(body_ps0) and listish[end + 1]:
            end += 1
        # a list whose items span several lines reads as loose paragraphs
        # (2026-12-01, Marijke): paragraph distance between items, line
        # distance inside an item; a simple list stays at line distance
        multi = any(_multiline(k) for k in range(n, end + 1))
        between = layout["body"]["after_pt"] if multi else 0
        if n and not listish[n - 1] and not multi:
            # a simple list sits at line distance under its intro line; a
            # multi-line list keeps the normal paragraph distance there too
            Paragraph(body_ps0[n - 1], doc._body).paragraph_format.space_after = Pt(0)
        for k in range(n, end + 1):
            fmt0 = Paragraph(body_ps0[k], doc._body).paragraph_format
            if k == end:
                nxt_e = body_ps0[k + 1] if k + 1 < len(body_ps0) else None
                if nxt_e is not None and _is_attribution(nxt_e, attr_max):
                    # the source bound under the last quote item stays tight
                    fmt0.space_after = Pt(0)
                    fmt0.keep_with_next = True
                else:
                    fmt0.space_after = Pt(layout["list"]["after_pt"])
            elif _indented(body_ps0[k + 1]) and not _is_list_item_el(body_ps0[k + 1]):
                fmt0.space_after = Pt(0)  # its own follow-up line: line distance
            else:
                fmt0.space_after = Pt(between)
        n = end + 1

    # a plain paragraph between two items of the same list is the item's own
    # explanation and hangs under it at the list's text indent — unless it
    # ends in a colon, which announces the NEXT list (2026-12-04, Kristiaan:
    # "es gehört alles unter Marktnachfrage bzw. Wettbewerbsumfeld")
    for n9, p9 in enumerate(body_ps0):
        if listish[n9] or n9 == 0 or n9 + 1 >= len(body_ps0):
            continue
        if not (listish[n9 - 1] and _is_list_item_el(body_ps0[n9 + 1])):
            continue
        t9 = norm(_para_text(p9))
        if not t9 or t9.rstrip('\u201c\u201d"\u00bb\u00ab')[-1:] == ":":
            continue
        if _style_name(p9, doc) != roles["body"]:
            continue
        ind9 = ooxml.child(ooxml.ppr(p9), "w:ind", ooxml.PPR_ORDER)
        ind9.set(qn("w:left"), str(round(layout["list"]["indent_cm"] * 566.93)))
        ind9.attrib.pop(qn("w:hanging"), None)
        ind9.attrib.pop(qn("w:firstLine"), None)
        result.changes["0.25"] += 1

    # the fictional letters (an italic block with its own blank lines) keep
    # exactly the manuscript's blank-line rhythm — no style spacing on top —
    # and hold together, so a letter that no longer fits moves to its own
    # page as one piece (2026-11-30, Marijke)
    def _finish_letter(block: list[Any], blanks: int) -> None:
        if blanks == 0 or len(block) < 4:
            # not a letter after all: its italic blanks were only kept as
            # potential letter rhythm and go the way of every other blank
            # (the gap under "Anonymes Zitat …", 2026-12-02)
            for q in block:
                if _is_empty(q) and q.getparent() is not None:
                    q.getparent().remove(q)
                    result.changes["0.3"] += 1
            return
        # the letter is a set piece: its own page, nothing else on it
        # (2026-12-02, Marijke)
        Paragraph(block[0], doc._body).paragraph_format.page_break_before = True
        after_el = block[-1].getnext()
        while after_el is not None and after_el.tag == qn("w:p") and _is_empty(after_el):
            after_el = after_el.getnext()
        if after_el is not None and after_el.tag == qn("w:p"):
            Paragraph(after_el, doc._body).paragraph_format.page_break_before = True
        for q in block[:-1]:
            fmt = Paragraph(q, doc._body).paragraph_format
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)
            fmt.keep_with_next = True
        last_fmt = Paragraph(block[-1], doc._body).paragraph_format
        last_fmt.space_before = Pt(0)
        last_fmt.space_after = Pt(layout["body"]["after_pt"])

    block: list[Any] = []
    blanks = 0
    for p in [e for e in doc.element.body.iterchildren() if e.tag == qn("w:p")]:
        if _is_empty(p) and any(
            i.get(qn("w:val")) not in ("0", "false") for i in p.iter(qn("w:i"))
        ):
            block.append(p)
            blanks += 1
        elif (
            _is_italic_para(p)
            and not _is_coloured_para(p)
            and p.find(f"{qn('w:pPr')}/{qn('w:numPr')}") is None
            and _style_name(p, doc) != "List Paragraph"
        ):
            block.append(p)
        else:
            _finish_letter(block, blanks)
            block, blanks = [], 0
    _finish_letter(block, blanks)

    # the space above a subchapter or subheading is exactly the style's own
    # (2026-11-30, Marijke: it looked uneven) — the paragraph before it gives
    # up its space-after, whatever its style would add
    body_children = list(doc.element.body.iterchildren())
    for n, hp in enumerate(body_children):
        if hp.tag != qn("w:p") or _style_name(hp, doc) not in ("Heading 2", "Heading 3"):
            continue
        before_h = body_children[n - 1] if n else None
        if before_h is not None and before_h.tag == qn("w:p"):
            Paragraph(before_h, doc._body).paragraph_format.space_after = Pt(0)

    # a caption right after a table gets breathing room above it (2026-11-30)
    for n, cp in enumerate(body_children):
        is_caption = cp.tag == qn("w:p") and _style_name(cp, doc) == "Caption" and n
        if is_caption and body_children[n - 1].tag == qn("w:tbl"):
            Paragraph(cp, doc._body).paragraph_format.space_before = Pt(
                layout["caption"].get("after_table_pt", 6)
            )

    # a line the manuscript "indented" with a stray leading space, directly
    # under a list item, belongs to that item: it gets the item's text indent
    for lp in leading_spaced:
        if _sentence_like(lp):
            # a stray leading space on its own sentence is not a follow-up
            # line ("Wenn die Marge steigt …", 2026-12-02)
            continue
        prev_p = lp.getprevious()
        while prev_p is not None and prev_p.tag != qn("w:p"):
            prev_p = prev_p.getprevious()
        if prev_p is None:
            continue
        ppr_prev = prev_p.find(qn("w:pPr"))
        is_item = ppr_prev is not None and (
            ppr_prev.find(qn("w:numPr")) is not None or _style_name(prev_p, doc) == "List Paragraph"
        )
        if not is_item:
            continue
        ind_prev = ppr_prev.find(qn("w:ind")) if ppr_prev is not None else None
        left = ind_prev.get(qn("w:left")) if ind_prev is not None else None
        ind = ooxml.child(ooxml.ppr(lp), "w:ind", ooxml.PPR_ORDER)
        ind.set(qn("w:left"), left or str(int(layout["list"]["indent_cm"] * 566.93)))

    _link_references(doc, result, labels.get("figure", []))

    # links: removed on purpose go; in print, link styling goes (Q22)
    for h in list(doc.element.body.iter(qn("w:hyperlink"))):
        rid = h.get(qn("r:id"))
        if not rid:
            continue  # internal links (table of contents) stay as they are
        target = str(doc.part.rels[rid].target_ref) if rid in doc.part.rels else ""
        runs = [r for r in h if r.tag == qn("w:r")]
        if target in removed_links:
            for r in runs:
                h.addprevious(r)
            h.getparent().remove(h)
        if target in removed_links or not ebook:
            for r in runs:
                rp = r.find(qn("w:rPr"))
                if rp is not None:
                    for tag in ("rStyle", "color", "u"):
                        for e in rp.findall(qn(f"w:{tag}")):
                            rp.remove(e)

    result.changes["0.13"] = _manual_layout(doc, layout.get("manual_layout") or [])
    result.swapped = _swap_images(doc, swaps or {})
    result.changes["0.10"] = len(result.swapped)
    result.styled |= _tables(doc, roles, layout, mode)
    if ebook:
        _ebook_paragraphs(
            doc,
            result.changes,
            attr_max,
            roles["lead_in"],
            roles["body"],
            result.attr_tails,
            sources_items,
        )
    _fit_images(doc, layout, mode)

    # page-flow rules, after every split and style is final (2026-12-02,
    # Marijke): a caption never starts a new page away from its image or
    # table; a table without a caption still gets air before the next text;
    # and a one-line paragraph is never the last thing on a page while the
    # text simply continues under it (before a heading it may close the page)
    flow_children = list(doc.element.body.iterchildren())
    keep_chars = int(layout["body"].get("keepnext_chars", 80))
    body_role = roles["body"]
    tbl_cfg = layout.get("table", {})
    for n, cp in enumerate(flow_children):
        if cp.tag == qn("w:tbl"):
            # air above and below a table (2026-12-02, Marijke): the text
            # before it gives way, and text after it (a caption keeps its own
            # tuned gap) stands off
            prev_t = flow_children[n - 1] if n else None
            if prev_t is not None and prev_t.tag == qn("w:p") and not _is_empty(prev_t):
                Paragraph(prev_t, doc._body).paragraph_format.space_after = Pt(
                    tbl_cfg.get("before_pt", 10)
                )
            nxt_t = flow_children[n + 1] if n + 1 < len(flow_children) else None
            if (
                nxt_t is not None
                and nxt_t.tag == qn("w:p")
                and _style_name(nxt_t, doc) != "Caption"
                and not _is_empty(nxt_t)
            ):
                Paragraph(nxt_t, doc._body).paragraph_format.space_before = Pt(
                    tbl_cfg.get("text_after_pt", 10)
                )
            continue
        if cp.tag != qn("w:p"):
            continue
        if _style_name(cp, doc) == "Caption" and n:
            above = flow_children[n - 1]
            if above.tag == qn("w:p"):
                Paragraph(above, doc._body).paragraph_format.keep_with_next = True
            elif above.tag == qn("w:tbl"):
                rows_above = above.findall(qn("w:tr"))
                if rows_above:
                    for rp2 in rows_above[-1].iter(qn("w:p")):
                        Paragraph(rp2, doc._body).paragraph_format.keep_with_next = True
            continue
        if _style_name(cp, doc) == body_role and n + 1 < len(flow_children):
            t2 = norm(_para_text(cp))
            if not t2 or len(t2) > keep_chars:
                continue
            nxt2 = flow_children[n + 1]
            if nxt2.tag != qn("w:p"):
                continue  # a table is its own block
            ns2 = _style_name(nxt2, doc)
            if ns2.startswith("Heading") or ns2 in breakers or ns2 == "Caption":
                continue
            if nxt2.find(f"{qn('w:pPr')}/{qn('w:pageBreakBefore')}") is not None:
                continue
            Paragraph(cp, doc._body).paragraph_format.keep_with_next = True

    # table of contents (Q6–Q8): replaces the typed one, after its title.
    # The e-book's contents and lists carry no page numbers (2026-12-05,
    # Marijke) — \\n keeps Word from refilling them; the paperback keeps them
    toc_instr = f'TOC \\o "1-{result.toc_depth}" \\h \\z \\u' + ("" if toc_numbers else " \\n")
    entries = [(f"toc {min(lvl, 3)}", txt, mark) for lvl, txt, mark in result.toc_entries]
    toc_ps = _toc_paragraphs(doc, toc_instr, entries, pages, numbers=toc_numbers)
    if toc_anchor is None:
        # no typed table of contents: a generated title right before the book starts
        first_h1 = next(
            (
                p
                for p in doc.element.body.iterchildren()
                if p.tag == qn("w:p") and _style_name(p, doc).lower() == "heading 1"
            ),
            None,
        )
        if first_h1 is not None:
            toc_anchor = _gen_title(doc, (labels.get("toc") or ["Contents"])[0], roles)
            first_h1.addprevious(toc_anchor)
    if toc_anchor is not None:
        anchor = toc_anchor
        for p in toc_ps:
            anchor.addnext(p)
            anchor = p
    # lists of figures and tables at the back (Q8)
    final_sect = doc.element.body.find(qn("w:sectPr"))
    fig_label = (labels.get("figure") or ["Abbildung"])[0].rstrip(".")
    tab_label = (labels.get("table") or ["Tabelle"])[0].rstrip(".")
    for title, label, items in (
        (labels.get("figures_list", "List of Figures"), fig_label, result.figure_entries),
        (labels.get("tables_list", "List of Tables"), tab_label, result.table_entries),
    ):
        if not items:
            continue
        block = [_gen_title(doc, title, roles)]
        result.list_titles.append(title)
        block += _toc_paragraphs(
            doc,
            f'TOC \\h \\z \\c "{label}"' + ("" if toc_numbers else " \\n"),
            [("table of figures", t, m) for t, m in items],
            pages,
            numbers=toc_numbers,
        )
        for p in block:
            final_sect.addprevious(p)

    # sections: front matter without page numbers, the book with them (Q17)
    sec = doc.sections[0]
    _page_setup(sec, layout, mode)
    if not ebook:
        first_heading = next(
            (
                p
                for p in doc.element.body.iterchildren()
                if p.tag == qn("w:p") and _style_name(p, doc).lower() == "heading 1"
            ),
            None,
        )
        if first_heading is not None:
            prev = first_heading.getprevious()
            while prev is not None and prev.tag != qn("w:p"):
                prev = prev.getprevious()
            if prev is not None and _style_name(prev, doc) == roles["spacer"]:
                # the section break starts the new page; the spacer only adds the offset
                Paragraph(prev, doc._body).paragraph_format.page_break_before = False
                prev = prev.getprevious()
                while prev is not None and prev.tag != qn("w:p"):
                    prev = prev.getprevious()
            if prev is not None:
                import copy as _copy

                front_sect = _copy.deepcopy(final_sect)
                for ref in front_sect.findall(qn("w:footerReference")) + front_sect.findall(
                    qn("w:headerReference")
                ):
                    front_sect.remove(ref)
                ty = front_sect.find(qn("w:type"))
                if ty is None:
                    ty = OxmlElement("w:type")
                    front_sect.insert(0, ty)
                ty.set(qn("w:val"), "nextPage")
                ooxml.ppr(prev).append(front_sect)
        for s in doc.sections:
            _page_setup(s, layout, mode)
        main = doc.sections[-1]
        main.footer.is_linked_to_previous = False
        main.even_page_footer.is_linked_to_previous = False
        _page_number_footer(main.footer, WD_ALIGN_PARAGRAPH.RIGHT, "Footer")
        _page_number_footer(main.even_page_footer, WD_ALIGN_PARAGRAPH.LEFT, "Footer")
        if len(doc.sections) > 1:
            fs = doc.sections[0]
            fs.footer.is_linked_to_previous = True
            fs.even_page_footer.is_linked_to_previous = True
    else:
        for s in doc.sections:
            s.footer.is_linked_to_previous = True
            s.header.is_linked_to_previous = True
            for ref in s._sectPr.findall(qn("w:footerReference")) + s._sectPr.findall(
                qn("w:headerReference")
            ):
                s._sectPr.remove(ref)
        # no page numbers in the e-book (2026-12-05, Marijke) — an e-reader
        # numbers its own pages; the paperback carries the centred numbers
    _settings(doc, mode)
    ooxml.normalize_order(doc.element)
    ooxml.normalize_order(doc.styles.element)
    doc.save(str(out))
    return result
