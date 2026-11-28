"""Read a .docx into a plain model: blocks in document order, with the visible
text and the *effective* formatting (direct formatting, else the style chain,
else the document defaults).

Read-only: this module never writes to the manuscript.
"""

from __future__ import annotations

import contextlib
import io
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn
from lxml import etree
from PIL import Image

EMU_PER_CM = 360000
TWIP_PER_CM = 566.929
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
NS = {"w": W, "a": A, "r": R, "wp": WP, "m": M}

_NOTE_SKIP = {"separator", "continuationSeparator", "continuationNotice"}


@dataclass
class ImageRef:
    part: str
    content_type: str
    px: tuple[int, int] | None  # None for vector formats
    placed_cm: tuple[float, float]
    floating: bool
    linked: bool
    alt: str


@dataclass
class Para:
    idx: int  # block index in document order
    text: str  # visible text; manual line breaks as \n, tabs as \t
    style: str
    size: float  # largest effective size of the visible text (pt)
    bold: bool  # all visible text bold
    italic: bool  # all visible text italic
    any_bold: bool
    any_italic: bool
    font: str | None  # dominant effective font
    align: str | None
    list_item: bool  # a real Word list (numPr)
    in_table: bool = False
    line_breaks: int = 0
    page_breaks: int = 0
    images: list[ImageRef] = field(default_factory=list)
    langs: Counter[str] = field(default_factory=Counter)
    fonts: Counter[str] = field(default_factory=Counter)
    sizes: Counter[float] = field(default_factory=Counter)
    hyperlinks: list[str] = field(default_factory=list)
    footnote_refs: int = 0
    hidden_chars: int = 0
    tracked_changes: int = 0
    direct_size: bool = False  # a size set by hand on some run
    # every visible run: (text, effective flags, font) — for the checker's
    # emphasis checks (Appendix A section 2)
    runs: list[tuple[str, frozenset[str], str | None]] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.text.strip() and not self.images


@dataclass
class Table:
    idx: int
    rows: int
    cols: int
    merged: bool
    header_repeat: bool
    width_cm: float | None
    nested: int
    paragraphs: list[Para]


@dataclass
class Doc:
    path: Path
    blocks: list[Para | Table]
    footnotes: list[str]
    endnotes: list[str]
    comments: int
    objects: Counter[str]
    styles_used: Counter[str]
    page_cm: tuple[float, float]
    margins_cm: dict[str, float]
    sections: int
    default_size: float
    charts: int

    @property
    def paragraphs(self) -> list[Para]:
        return [b for b in self.blocks if isinstance(b, Para)]

    @property
    def tables(self) -> list[Table]:
        return [b for b in self.blocks if isinstance(b, Table)]

    def all_paragraphs(self) -> list[Para]:
        out: list[Para] = []
        for b in self.blocks:
            out.extend(b.paragraphs if isinstance(b, Table) else [b])
        return out


class _Styles:
    """Effective run properties from the style chain and document defaults."""

    def __init__(self, document: Any, theme_fonts: dict[str, str]) -> None:
        root = document.styles.element
        self.default_size = 11.0
        self.default_font: str | None = None
        sz = root.find(f"{{{W}}}docDefaults/{{{W}}}rPrDefault/{{{W}}}rPr/{{{W}}}sz")
        if sz is not None:
            self.default_size = int(sz.get(qn("w:val"))) / 2
        rf = root.find(f"{{{W}}}docDefaults/{{{W}}}rPrDefault/{{{W}}}rPr/{{{W}}}rFonts")
        self.theme_fonts = theme_fonts
        if rf is not None:
            self.default_font = _font_of(rf, theme_fonts)
        self.by_id: dict[str, Any] = {}
        self.default_para = "Normal"
        for st in root.findall(f"{{{W}}}style"):
            self.by_id[st.get(qn("w:styleId"))] = st
            if (
                st.get(qn("w:type")) == "paragraph"
                and _onoff(st) is not False
                and st.get(qn("w:default")) in ("1", "true", "on")
            ):
                self.default_para = str(st.get(qn("w:styleId")))

    def _chain(self, style_id: str | None) -> list[Any]:
        out = []
        seen = set()
        while style_id and style_id in self.by_id and style_id not in seen:
            seen.add(style_id)
            st = self.by_id[style_id]
            out.append(st)
            based = st.find(f"{{{W}}}basedOn")
            style_id = based.get(qn("w:val")) if based is not None else None
        return out

    def prop(self, style_id: str | None, tag: str) -> Any:
        for st in self._chain(style_id):
            el = st.find(f"{{{W}}}rPr/{{{W}}}{tag}")
            if el is not None:
                return el
        return None

    def name(self, style_id: str | None) -> str:
        if style_id and style_id in self.by_id:
            n = self.by_id[style_id].find(f"{{{W}}}name")
            if n is not None:
                return str(n.get(qn("w:val")))
        return "Normal"


def _onoff(el: Any) -> bool | None:
    if el is None:
        return None
    val = el.get(qn("w:val"))
    return val not in ("0", "false", "off")


def _font_of(rfonts: Any, theme: dict[str, str]) -> str | None:
    if rfonts is None:
        return None
    if rfonts.get(qn("w:ascii")):
        return str(rfonts.get(qn("w:ascii")))
    th = rfonts.get(qn("w:asciiTheme"))
    if th:
        return theme.get("major" if th.startswith("major") else "minor")
    return None


def _theme_fonts(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.startswith("word/theme/")]
        if not names:
            return out
        root = etree.fromstring(z.read(names[0]))
    for kind in ("major", "minor"):
        el = root.find(f".//{{{A}}}{kind}Font/{{{A}}}latin")
        if el is not None and el.get("typeface"):
            out[kind] = str(el.get("typeface"))
    return out


def _in_textbox(el: Any, stop: Any) -> bool:
    p = el.getparent()
    while p is not None and p is not stop:
        if p.tag in (qn("w:txbxContent"),):
            return True
        p = p.getparent()
    return False


def _image(document: Any, drawing: Any) -> ImageRef | None:
    blip = drawing.find(f".//{{{A}}}blip")
    if blip is None:
        return None
    rid = blip.get(f"{{{R}}}embed")
    linked = False
    if not rid:
        rid = blip.get(f"{{{R}}}link")
        linked = True
    floating = drawing.find(f"{{{WP}}}anchor") is not None
    holder = drawing.find(f"{{{WP}}}anchor") if floating else drawing.find(f"{{{WP}}}inline")
    ext = holder.find(f"{{{WP}}}extent") if holder is not None else None
    cx = int(ext.get("cx")) if ext is not None else 0
    cy = int(ext.get("cy")) if ext is not None else 0
    docpr = holder.find(f"{{{WP}}}docPr") if holder is not None else None
    alt = (docpr.get("descr") or "") if docpr is not None else ""
    part_name, ctype, px = "", "", None
    if rid and not linked and rid in document.part.related_parts:
        part = document.part.related_parts[rid]
        part_name, ctype = str(part.partname), str(part.content_type)
        if not ctype.endswith(("emf", "wmf", "svg+xml")):
            try:
                with Image.open(io.BytesIO(part.blob)) as im:
                    px = (int(im.size[0]), int(im.size[1]))
            except Exception:  # an unreadable image is reported, not fatal
                px = None
    return ImageRef(
        part=part_name,
        content_type=ctype,
        px=px,
        placed_cm=(cx / EMU_PER_CM, cy / EMU_PER_CM),
        floating=floating,
        linked=linked,
        alt=alt,
    )


def _paragraph(document: Any, p_el: Any, idx: int, styles: _Styles, in_table: bool) -> Para:
    ppr = p_el.find(qn("w:pPr"))
    style_id = None
    align = None
    list_item = False
    if ppr is not None:
        ps = ppr.find(qn("w:pStyle"))
        style_id = ps.get(qn("w:val")) if ps is not None else None
        jc = ppr.find(qn("w:jc"))
        align = jc.get(qn("w:val")) if jc is not None else None
        num = ppr.find(qn("w:numPr"))
        list_item = num is not None
        nid = num.find(qn("w:numId")) if num is not None else None
        if nid is not None and nid.get(qn("w:val")) == "0":
            off = True  # numbering switched off for this paragraph (no bullet)
            list_item = False
        else:
            off = False
    else:
        off = False
    if not list_item and not off and style_id:
        for st in styles._chain(style_id):
            if st.find(f"{{{W}}}pPr/{{{W}}}numPr") is not None:
                list_item = True
                break
    para = Para(
        idx=idx,
        text="",
        style=styles.name(style_id or styles.default_para),
        size=0.0,
        bold=False,
        italic=False,
        any_bold=False,
        any_italic=False,
        font=None,
        align=align,
        list_item=list_item,
        in_table=in_table,
    )
    parts: list[str] = []
    vis_bold: list[bool] = []
    vis_italic: list[bool] = []
    font_chars: Counter[str] = Counter()
    for r in p_el.iter(qn("w:r")):
        if _in_textbox(r, p_el):
            continue
        if r.getparent().tag == qn("w:del"):
            continue
        rpr = r.find(qn("w:rPr"))
        rstyle = None
        if rpr is not None and rpr.find(qn("w:rStyle")) is not None:
            rstyle = rpr.find(qn("w:rStyle")).get(qn("w:val"))

        def direct(tag: str, _rpr: Any = rpr) -> Any:
            return _rpr.find(qn(f"w:{tag}")) if _rpr is not None else None

        vanish = _onoff(direct("vanish"))
        sz = direct("sz")
        if sz is not None:
            size = int(sz.get(qn("w:val"))) / 2
            para.direct_size = True
        else:
            el = styles.prop(rstyle, "sz") or styles.prop(style_id or styles.default_para, "sz")
            size = int(el.get(qn("w:val"))) / 2 if el is not None else styles.default_size
        b = _onoff(direct("b"))
        if b is None:
            b = bool(
                _onoff(styles.prop(rstyle, "b"))
                or _onoff(styles.prop(style_id or styles.default_para, "b"))
            )
        i = _onoff(direct("i"))
        if i is None:
            i = bool(
                _onoff(styles.prop(rstyle, "i"))
                or _onoff(styles.prop(style_id or styles.default_para, "i"))
            )
        font = _font_of(direct("rFonts"), styles.theme_fonts)
        if font is None:
            font = (
                _font_of(styles.prop(rstyle, "rFonts"), styles.theme_fonts)
                or _font_of(
                    styles.prop(style_id or styles.default_para, "rFonts"),
                    styles.theme_fonts,
                )
                or styles.default_font
            )
        flags = set()
        if any(anc.tag == qn("w:hyperlink") for anc in r.iterancestors(qn("w:hyperlink"))):
            flags.add("link")
        if b:
            flags.add("bold")
        if i:
            flags.add("italic")
        for tag, name in (
            ("strike", "strike"),
            ("dstrike", "strike"),
            ("caps", "caps"),
            ("smallCaps", "smallcaps"),
        ):
            v = _onoff(direct(tag))
            if v is None:
                v = _onoff(styles.prop(rstyle, tag)) or _onoff(
                    styles.prop(style_id or styles.default_para, tag)
                )
            if v:
                flags.add(name)
        u = (
            direct("u")
            if direct("u") is not None
            else (styles.prop(rstyle, "u") or styles.prop(style_id or styles.default_para, "u"))
        )
        if u is not None and u.get(qn("w:val")) not in (None, "none"):
            flags.add("underline")
        va = (
            direct("vertAlign")
            if direct("vertAlign") is not None
            else (
                styles.prop(rstyle, "vertAlign")
                or styles.prop(style_id or styles.default_para, "vertAlign")
            )
        )
        if va is not None and va.get(qn("w:val")) in ("superscript", "subscript"):
            flags.add(str(va.get(qn("w:val"))))
        lang = direct("lang")
        if lang is not None and lang.get(qn("w:val")):
            para.langs[str(lang.get(qn("w:val")))] += 1
        text = []
        for ch in r:
            tag = etree.QName(ch).localname
            if tag == "t":
                text.append(ch.text or "")
            elif tag == "tab":
                text.append("\t")
            elif tag in ("br", "cr"):
                kind = ch.get(qn("w:type"))
                if kind == "page":
                    para.page_breaks += 1
                elif kind != "column":
                    para.line_breaks += 1
                    text.append("\n")
            elif tag == "noBreakHyphen":
                text.append("‑")
            elif tag == "softHyphen":
                text.append("­")
            elif tag == "sym":
                code = ch.get(qn("w:char")) or ""
                with contextlib.suppress(ValueError):
                    text.append(chr(int(code, 16)))
            elif tag == "footnoteReference":
                para.footnote_refs += 1
            elif tag == "drawing":
                img = _image(document, ch)
                if img is not None:
                    para.images.append(img)
        chunk = "".join(text)
        if vanish:
            para.hidden_chars += len(chunk)
            continue
        parts.append(chunk)
        if chunk:
            para.runs.append((chunk, frozenset(flags), font))
        visible = len(chunk.strip())
        if visible:
            para.sizes[size] += visible
            vis_bold.append(bool(b))
            vis_italic.append(bool(i))
            if font:
                font_chars[font] += visible
                para.fonts[font] += visible
            para.size = max(para.size, size)
    para.text = "".join(parts)
    para.bold = bool(vis_bold) and all(vis_bold)
    para.italic = bool(vis_italic) and all(vis_italic)
    para.any_bold = any(vis_bold)
    para.any_italic = any(vis_italic)
    para.font = font_chars.most_common(1)[0][0] if font_chars else None
    if para.size == 0.0:
        para.size = styles.default_size
    para.tracked_changes = len(p_el.findall(f".//{{{W}}}ins")) + len(p_el.findall(f".//{{{W}}}del"))
    for h in p_el.iter(qn("w:hyperlink")):
        rid = h.get(f"{{{R}}}id")
        target = h.get(qn("w:anchor")) or ""
        if rid and rid in document.part.rels:
            target = str(document.part.rels[rid].target_ref)
        para.hyperlinks.append(target)
    return para


def _notes(document: Any, reltype_suffix: str, tag: str) -> list[str]:
    for rel in document.part.rels.values():
        if rel.reltype.endswith(reltype_suffix) and not rel.is_external:
            root = etree.fromstring(rel.target_part.blob)
            out = []
            for note in root.findall(f"{{{W}}}{tag}"):
                if note.get(qn("w:type")) in _NOTE_SKIP:
                    continue
                out.append("".join(t.text or "" for t in note.iter(qn("w:t"))))
            return out
    return []


def _count_comments(document: Any) -> int:
    for rel in document.part.rels.values():
        if rel.reltype.endswith("/comments") and not rel.is_external:
            root = etree.fromstring(rel.target_part.blob)
            return len(root.findall(f"{{{W}}}comment"))
    return 0


def read(path: Path) -> Doc:
    document = Document(str(path))
    styles = _Styles(document, _theme_fonts(path))
    body = document.element.body
    blocks: list[Para | Table] = []
    styles_used: Counter[str] = Counter()
    for idx, el in enumerate(body.iterchildren()):
        if el.tag == qn("w:p"):
            p = _paragraph(document, el, idx, styles, in_table=False)
            blocks.append(p)
            if p.text.strip():
                styles_used[p.style] += 1
        elif el.tag == qn("w:tbl"):
            rows = el.findall(qn("w:tr"))
            grid = el.findall(f"{{{W}}}tblGrid/{{{W}}}gridCol")
            width = sum(int(g.get(qn("w:w")) or 0) for g in grid) / TWIP_PER_CM if grid else None
            merged = bool(el.findall(f".//{{{W}}}gridSpan")) or bool(
                el.findall(f".//{{{W}}}vMerge")
            )
            first = rows[0] if rows else None
            header = bool(
                first is not None and first.find(f"{{{W}}}trPr/{{{W}}}tblHeader") is not None
            )
            paras = [
                _paragraph(document, p_el, idx, styles, in_table=True)
                for p_el in el.iter(qn("w:p"))
            ]
            blocks.append(
                Table(
                    idx=idx,
                    rows=len(rows),
                    cols=len(grid) or max((len(r.findall(qn("w:tc"))) for r in rows), default=0),
                    merged=merged,
                    header_repeat=header,
                    width_cm=width,
                    nested=len(el.findall(f".//{{{W}}}tc//{{{W}}}tbl")),
                    paragraphs=paras,
                )
            )
    objects: Counter[str] = Counter()
    xml = etree.tostring(body)
    objects["equations"] = len(body.findall(f".//{{{M}}}oMath"))
    objects["text boxes"] = len(body.findall(f".//{{{W}}}txbxContent"))
    objects["legacy shapes (VML)"] = len(body.findall(f".//{{{W}}}pict"))
    objects["embedded objects (OLE)"] = len(body.findall(f".//{{{W}}}object"))
    objects["diagrams (SmartArt)"] = xml.count(b"drawingml/2006/diagram")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
    objects["ink drawings"] = sum(
        1 for n in names if n.startswith("word/ink/") and n.endswith(".xml")
    )
    charts = sum(1 for n in names if re.fullmatch(r"word/charts/chart\d+\.xml", n))
    sec = document.sections[0]
    return Doc(
        path=path,
        blocks=blocks,
        footnotes=_notes(document, "/footnotes", "footnote"),
        endnotes=_notes(document, "/endnotes", "endnote"),
        comments=_count_comments(document),
        objects=+objects,
        styles_used=styles_used,
        page_cm=((sec.page_width or 0) / EMU_PER_CM, (sec.page_height or 0) / EMU_PER_CM),
        margins_cm={
            "left": (sec.left_margin or 0) / EMU_PER_CM,
            "right": (sec.right_margin or 0) / EMU_PER_CM,
            "top": (sec.top_margin or 0) / EMU_PER_CM,
            "bottom": (sec.bottom_margin or 0) / EMU_PER_CM,
        },
        sections=len(document.sections),
        default_size=styles.default_size,
        charts=charts,
    )
