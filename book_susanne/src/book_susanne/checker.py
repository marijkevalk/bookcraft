"""The checker (PRD F8, Appendix A): is the output exactly the original?

Every output is compared with the original. Everything must be identical
except the allowed changes (Appendix A, section 0); anything else fails.
Each check reports passed / failed / not run (with why) — never "passed"
unless it ran.

Independence: the text checks read both files with their own XML walker
(`text_stream`), not with the reader the analysis and formatter use, so a bug
in one is caught by the other.
"""

from __future__ import annotations

import contextlib
import hashlib
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

from book_susanne import docxread
from book_susanne.structure import norm

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"


def _w(tag: str) -> str:
    return f"{{{W}}}{tag}"


GENERATED_STYLE = re.compile(r"^(BSGen|TOC\d|TOCHeading|TableofFigures|Verzeichnis\d)", re.I)
GENERATED_FIELDS = ("TOC", "INDEX", "PAGE", "NUMPAGES", "SECTIONPAGES")
SAMPLE = 8

PASSED, FAILED, NOT_RUN = "passed", "failed", "not run"


@dataclass
class Result:
    id: str
    title: str
    status: str
    gate: bool = False
    detail: str = ""
    items: list[str] = field(default_factory=list)


@dataclass
class Context:
    """What the checker needs to know about the run."""

    mode: str  # "print" | "ebook" | "preview"
    layout: dict[str, Any]
    # paragraphs removed on purpose (norm text, in document order); each entry
    # removes only its first occurrence, so a real heading with the same text
    # as a typed table-of-contents line stays
    removed_paragraphs: list[str] = field(default_factory=list)
    removed_links: set[str] = field(default_factory=set)  # link targets removed on purpose
    swapped_images: set[str] = field(default_factory=set)  # sha256 of originals swapped (F7)


# --------------------------------------------------------------------------- #
# The checker's own text reader
# --------------------------------------------------------------------------- #


@dataclass
class StreamPara:
    text: str
    style: str
    in_table: bool


def text_stream(path: Path) -> list[StreamPara]:
    """Visible body text, paragraph by paragraph, in document order.

    Skips: deleted text, field codes, the results of generated fields (table
    of contents, lists, page numbers), generated paragraphs, text boxes (they
    have their own check, 1.7).
    """
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(_w("body"))
    out: list[StreamPara] = []
    fields: list[dict[str, Any]] = []  # open complex fields: {"instr", "result"}
    skip_depth = 0
    table_depth = 0
    buf: list[str] = []
    style = ""

    def generated_field_open() -> bool:
        return any(
            f["result"] and f["instr"].strip().upper().startswith(GENERATED_FIELDS) for f in fields
        )

    for event, el in etree.iterwalk(body, events=("start", "end")):
        tag = etree.QName(el).localname
        if tag in ("txbxContent", "del", "fldSimple") and el.tag.startswith(f"{{{W}}}"):
            if tag == "fldSimple":
                instr = (el.get(_w("instr")) or "").strip().upper()
                if not instr.startswith(GENERATED_FIELDS):
                    continue
            skip_depth += 1 if event == "start" else -1
            continue
        if tag == "tbl":
            table_depth += 1 if event == "start" else -1
            continue
        if tag == "p" and el.tag == _w("p"):
            if event == "start":
                buf = []
                ps = el.find(f"{_w('pPr')}/{_w('pStyle')}")
                style = ps.get(_w("val")) if ps is not None else ""
            elif skip_depth == 0 and not GENERATED_STYLE.match(style or ""):
                out.append(StreamPara("".join(buf), style or "", table_depth > 0))
            continue
        if event != "start" or skip_depth:
            continue
        if tag == "fldChar":
            kind = el.get(_w("fldCharType"))
            if kind == "begin":
                fields.append({"instr": "", "result": False})
            elif kind == "separate" and fields:
                fields[-1]["result"] = True
            elif kind == "end" and fields:
                fields.pop()
            continue
        if tag == "instrText":
            if fields:
                fields[-1]["instr"] += el.text or ""
            continue
        if generated_field_open():
            continue
        if fields and not fields[-1]["result"]:
            continue  # inside a field code
        if tag == "t":
            buf.append(el.text or "")
        elif tag == "tab" and etree.QName(el.getparent()).localname == "r":
            buf.append("\t")
        elif tag in ("br", "cr") and el.get(_w("type")) not in ("page", "column"):
            buf.append("\n")
        elif tag == "noBreakHyphen":
            buf.append("‑")
        elif tag == "softHyphen":
            buf.append("­")
        elif tag == "sym":
            with contextlib.suppress(ValueError):
                buf.append(chr(int(el.get(_w("char")) or "", 16)))
    return out


def _paras(stream: list[StreamPara], ctx: Context, original: bool) -> list[str]:
    """Paragraph texts that must match: removed-on-purpose ones dropped from the
    original; empty ones dropped (0.3); line breaks split in the e-book (0.5)."""
    out: list[str] = []
    remove = Counter(ctx.removed_paragraphs) if original else Counter()
    for p in stream:
        t = p.text
        if remove[norm(t)] > 0:
            remove[norm(t)] -= 1
            continue
        pieces = t.split("\n") if (ctx.mode == "ebook" and original) else [t]
        out.extend(x for x in pieces if x.strip())
    return out


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #


def _first_diff(a: str, b: str, around: int = 30) -> str:
    n = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    lo, hi = max(0, n - around), n + around
    return f"original “…{a[lo:hi]}…” vs output “…{b[lo:hi]}…”"


def _seq_diff(a: list[str], b: list[str]) -> list[str]:
    import difflib

    items = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        left = " | ".join(a[i1:i2])[:120]
        right = " | ".join(b[j1:j2])[:120]
        items.append(f"{op}: original “{left}” → output “{right}”")
        if len(items) >= SAMPLE:
            break
    return items


_NUM = re.compile(r"\d+(?:[.,]\d+)*(?:\s?%)?")
_GAP = re.compile(r"\s+")


def _gaps(text: str) -> list[str]:
    """Whitespace between words, by kind: space, double space, no-break space, tab, line break."""
    out = []
    for g in _GAP.findall(text.strip()):
        if "\n" in g:
            out.append("break")
        elif "\t" in g:
            out.append("tab")
        elif " " in g:
            out.append("nbsp")
        elif len(g) > 1:
            out.append("double")
        else:
            out.append("space")
    return out


def check_text(orig: list[StreamPara], out: list[StreamPara], ctx: Context) -> list[Result]:
    a, b = _paras(orig, ctx, True), _paras(out, ctx, False)
    res = []
    wa, wb = " ".join(a).split(), " ".join(b).split()
    res.append(
        Result(
            "1.1",
            "Word sequence",
            PASSED if wa == wb else FAILED,
            True,
            f"{len(wa)} words in the original, {len(wb)} in the output",
            [] if wa == wb else _seq_diff(wa, wb),
        )
    )
    ca, cb = "".join(wa), "".join(wb)
    res.append(
        Result(
            "1.2",
            "Characters",
            PASSED if ca == cb else FAILED,
            True,
            "every character outside whitespace, exactly",
            [] if ca == cb else [_first_diff(ca, cb)],
        )
    )
    ga = [g for t in a for g in _gaps(t)]
    gb = [g for t in b for g in _gaps(t)]
    if ctx.mode == "ebook":
        ga = [g for g in ga if g != "break"]
    res.append(
        Result(
            "1.2.3",
            "Spaces: double spaces, no-break spaces, tabs",
            PASSED if ga == gb else FAILED,
            True,
            f"{Counter(ga).most_common()} vs {Counter(gb).most_common()}" if ga != gb else "",
        )
    )
    chars_a = sum(len(t) for t in a)
    chars_b = sum(len(t) for t in b)
    same = len(wa) == len(wb) and len(ca) == len(cb)
    res.append(
        Result(
            "1.3",
            "Counts",
            PASSED if same else FAILED,
            True,
            f"words {len(wa)} → {len(wb)}; characters without spaces {len(ca)} → {len(cb)};"
            f" with spaces {chars_a} → {chars_b}",
        )
    )
    na = _NUM.findall(" ".join(a))
    nb = _NUM.findall(" ".join(b))
    res.append(
        Result(
            "1.4",
            "Numbers",
            PASSED if na == nb else FAILED,
            True,
            f"{len(na)} numbers in the original, {len(nb)} in the output",
            [] if na == nb else _seq_diff(na, nb),
        )
    )
    pa = [norm(t) for t in a]
    pb = [norm(t) for t in b]
    res.append(
        Result(
            "1.5",
            "Paragraph order",
            PASSED if pa == pb else FAILED,
            True,
            f"{len(pa)} paragraphs",
            [] if pa == pb else _seq_diff(pa, pb),
        )
    )
    return res


def _xml(path: Path, name: str = "word/document.xml") -> Any:
    with zipfile.ZipFile(path) as z:
        return etree.fromstring(z.read(name)) if name in z.namelist() else None


def check_hidden(output: Path) -> Result:
    root = _xml(output)
    hidden = len(root.findall(f".//{_w('vanish')}"))
    tracked = len(root.findall(f".//{_w('ins')}")) + len(root.findall(f".//{_w('del')}"))
    comments = _xml(output, "word/comments.xml")
    n_comments = len(comments.findall(_w("comment"))) if comments is not None else 0
    bad = hidden or tracked or n_comments
    return Result(
        "1.6",
        "Hidden content",
        FAILED if bad else PASSED,
        True,
        f"hidden runs {hidden}, tracked changes {tracked}, comments {n_comments}",
    )


def _texts_in(path: Path, tag: str, inner: str) -> list[str]:
    root = _xml(path)
    return ["".join(t.text or "" for t in el.iter(inner)) for el in root.iter(tag)]


def check_boxes_and_equations(original: Path, output: Path) -> list[Result]:
    tb_a = _texts_in(original, _w("txbxContent"), _w("t"))
    tb_b = _texts_in(output, _w("txbxContent"), _w("t"))
    eq_a = _texts_in(original, f"{{{M}}}oMath", f"{{{M}}}t")
    eq_b = _texts_in(output, f"{{{M}}}oMath", f"{{{M}}}t")
    return [
        Result(
            "1.7",
            "Text in boxes and shapes",
            PASSED if tb_a == tb_b else FAILED,
            True,
            f"{len(tb_a)} text boxes → {len(tb_b)}",
        ),
        Result(
            "1.8",
            "Equations",
            PASSED if eq_a == eq_b else FAILED,
            True,
            f"{len(eq_a)} equations → {len(eq_b)}",
        ),
    ]


def check_no_added_breaks(original: Path, output: Path, ctx: Context) -> Result:
    def count(p: Path) -> Counter[str]:
        root = _xml(p)
        c: Counter[str] = Counter()
        c["soft hyphens"] = len(root.findall(f".//{_w('softHyphen')}"))
        c["no-break hyphens"] = len(root.findall(f".//{_w('noBreakHyphen')}"))
        c["line breaks"] = sum(
            1 for br in root.iter(_w("br")) if br.get(_w("type")) in (None, "textWrapping")
        )
        return c

    a, b = count(original), count(output)
    if ctx.mode == "ebook":
        ok = b["line breaks"] == 0 and all(
            b[k] <= a[k] for k in ("soft hyphens", "no-break hyphens")
        )
    else:
        ok = all(b[k] <= a[k] for k in a)
    return Result(
        "1.12",
        "No added breaks or hyphens",
        PASSED if ok else FAILED,
        True,
        f"original {dict(a)}, output {dict(b)}",
    )


# --- emphasis ---------------------------------------------------------------

EMPHASIS = {
    "2.1": ("Italic", {"italic"}),
    "2.2": ("Bold", {"bold"}),
    "2.3": ("Underline and strikethrough", {"underline", "strike"}),
    "2.4": ("Superscript and subscript", {"superscript", "subscript"}),
    "2.5": ("Capitals and small caps", {"caps", "smallcaps"}),
}


def _char_flags(doc: docxread.Doc, removed: list[str]) -> list[tuple[str, frozenset[str]]]:
    """(character, flags) for every non-whitespace character of the body text,
    in order — paragraphs removed on purpose left out (first occurrence each)."""
    out: list[tuple[str, frozenset[str]]] = []
    remove = Counter(removed)
    for p in doc.all_paragraphs():
        key = norm(p.text)
        if remove[key] > 0:
            remove[key] -= 1
            continue
        for text, flags, _font in p.runs:
            out.extend((ch, flags) for ch in text if not ch.isspace())
    return out


def check_emphasis(
    orig: docxread.Doc, out: docxread.Doc, styled: set[str], ctx: Context
) -> list[Result]:
    """Emphasis on exactly the same characters. `styled` are paragraph texts
    whose look is set by an agreed style (headings, captions) — their bold is
    the style's, so only italic, underline, super/subscript and caps count there."""
    a = _char_flags(orig, ctx.removed_paragraphs)
    b = _char_flags(out, [])
    res = []
    if "".join(c for c, _ in a) != "".join(c for c, _ in b):
        return [
            Result(k, t, NOT_RUN, True, "the text differs (see 1.2), so emphasis can't be lined up")
            for k, (t, _) in EMPHASIS.items()
        ]
    styled_chars: set[int] = set()
    pos = 0
    for p in out.all_paragraphs():
        n = sum(1 for text, _, _ in p.runs for ch in text if not ch.isspace())
        if norm(p.text) in styled:
            styled_chars.update(range(pos, pos + n))
        pos += n
    for key, (title, names) in EMPHASIS.items():
        diffs = []
        for i, ((_ch, fa), (_, fb)) in enumerate(zip(a, b, strict=True)):
            check = names - ({"bold"} if i in styled_chars else set())
            if (fa & check) != (fb & check):
                diffs.append(i)
        items = []
        for i in diffs[:SAMPLE]:
            ctx_txt = "".join(c for c, _ in a[max(0, i - 15) : i + 15])
            items.append(f"“…{ctx_txt}…” — {sorted(a[i][1] & names)} → {sorted(b[i][1] & names)}")
        res.append(
            Result(
                key,
                title,
                PASSED if not diffs else FAILED,
                True,
                f"{len(diffs)} characters differ" if diffs else "",
                items,
            )
        )
    return res


SYMBOL_FONTS = ("symbol", "wingdings", "webdings", "zapf dingbats", "marlett")


def check_symbol_fonts(orig: docxread.Doc, out: docxread.Doc) -> Result:
    def sym(doc: docxread.Doc) -> list[tuple[str, str]]:
        return [
            (text, font or "")
            for p in doc.all_paragraphs()
            for text, _, font in p.runs
            if font and font.lower().startswith(SYMBOL_FONTS)
        ]

    a, b = sym(orig), sym(out)
    return Result(
        "2.7",
        "Symbol and equation fonts",
        PASSED if a == b else FAILED,
        True,
        f"{len(a)} runs in a symbol font → {len(b)}",
    )


# --- structure --------------------------------------------------------------


def _headings(doc: docxread.Doc) -> list[tuple[int, str]]:
    out = []
    for p in doc.paragraphs:
        m = re.match(r"^(heading|überschrift)\s*(\d)", p.style.lower())
        if m:
            out.append((int(m.group(2)), norm(p.text)))
    return out


def check_structure(expected: list[tuple[int, str]], out: docxread.Doc) -> list[Result]:
    got = _headings(out)
    texts_ok = [t for _, t in expected] == [t for _, t in got]
    level1_e = [t for lv, t in expected if lv == 1]
    level1_g = [t for lv, t in got if lv == 1]
    empty = sum(1 for _, t in got if not t)
    in_tables = sum(
        1
        for p in out.all_paragraphs()
        if p.in_table and re.match(r"^(heading|überschrift)", p.style.lower())
    )
    return [
        Result(
            "3.2",
            "Heading text",
            PASSED if texts_ok else FAILED,
            True,
            f"{len(expected)} headings expected, {len(got)} found",
            [] if texts_ok else _seq_diff([t for _, t in expected], [t for _, t in got]),
        ),
        Result(
            "3.6",
            "Chapter count",
            PASSED if len(level1_e) == len(level1_g) else FAILED,
            False,
            f"{len(level1_e)} expected, {len(level1_g)} found",
        ),
        Result(
            "3.7",
            "Book-part order",
            PASSED if level1_e == level1_g else FAILED,
            True,
            "",
            [] if level1_e == level1_g else _seq_diff(level1_e, level1_g),
        ),
        Result(
            "3.8",
            "Clean headings",
            PASSED if not empty and not in_tables else FAILED,
            False,
            f"empty headings {empty}, headings in tables {in_tables}",
        ),
    ]


# --- lists ------------------------------------------------------------------


def check_lists(orig: docxread.Doc, out: docxread.Doc) -> list[Result]:
    a = [norm(p.text) for p in orig.all_paragraphs() if p.list_item and p.text.strip()]
    b = [norm(p.text) for p in out.all_paragraphs() if p.list_item and p.text.strip()]
    return [
        Result(
            "5.1",
            "List items",
            PASSED if a == b else FAILED,
            True,
            f"{len(a)} list items → {len(b)}",
            [] if a == b else _seq_diff(a, b),
        )
    ]


# --- images -----------------------------------------------------------------


@dataclass
class _Img:
    sha: str
    ratio: float
    crop: tuple[str, ...]
    cx_cm: float
    alt: str
    before: str
    after: str
    floating: bool
    linked: bool
    para_exact_spacing: bool


def _images(path: Path) -> list[_Img]:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        rels = etree.fromstring(z.read("word/_rels/document.xml.rels"))
        targets = {str(r.get("Id")): str(r.get("Target") or "") for r in rels}
        blobs = {}
        for rid, target in targets.items():
            name = "word/" + target if not target.startswith("/") else target.lstrip("/")
            if name in z.namelist():
                blobs[rid] = hashlib.sha256(z.read(name)).hexdigest()
    paras = [p for p in root.iter(_w("p"))]
    texts = ["".join(t.text or "" for t in p.iter(_w("t"))) for p in paras]
    out = []
    for n, p in enumerate(paras):
        spacing = p.find(f"{_w('pPr')}/{_w('spacing')}")
        exact = spacing is not None and spacing.get(_w("lineRule")) == "exact"
        for d in p.iter(_w("drawing")):
            blip = d.find(f".//{{{A}}}blip")
            if blip is None:
                continue
            embed = blip.get(f"{{{R}}}embed")
            linked = embed is None
            holder = d.find(f"{{{WP}}}anchor")
            floating = holder is not None
            holder = holder if floating else d.find(f"{{{WP}}}inline")
            ext = holder.find(f"{{{WP}}}extent") if holder is not None else None
            cx = int(ext.get("cx") or 0) if ext is not None else 0
            cy = int(ext.get("cy") or 0) if ext is not None else 0
            src = d.find(f".//{{{A}}}srcRect")
            crop = (
                tuple(sorted(f"{k!s}={v!s}" for k, v in src.attrib.items()))
                if src is not None
                else ()
            )
            docpr = holder.find(f"{{{WP}}}docPr") if holder is not None else None
            before = next((norm(t) for t in reversed(texts[:n]) if norm(t)), "")
            after = next((norm(t) for t in texts[n + 1 :] if norm(t)), "")
            out.append(
                _Img(
                    blobs.get(embed or "", ""),
                    round(cx / cy, 3) if cy else 0.0,
                    crop,
                    cx / 360000,
                    (docpr.get("descr") or "") if docpr is not None else "",
                    before,
                    after,
                    floating,
                    linked,
                    exact,
                )
            )
    return out


def check_images(original: Path, output: Path, ctx: Context) -> list[Result]:
    a, b = _images(original), _images(output)
    pg = ctx.layout["page"]
    text_w = pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"]
    same_count = len(a) == len(b)
    pairs = list(zip(a, b, strict=False))
    files = [
        n + 1
        for n, (x, y) in enumerate(pairs)
        if x.sha != y.sha and x.sha not in ctx.swapped_images
    ]
    moved = [n + 1 for n, (x, y) in enumerate(pairs) if (x.before, x.after) != (y.before, y.after)]
    distorted = [
        n + 1
        for n, (x, y) in enumerate(pairs)
        if abs(x.ratio - y.ratio) > 0.002 or x.crop != y.crop
    ]
    too_wide = [n + 1 for n, y in enumerate(b) if y.cx_cm > text_w + 0.01]
    alt = [n + 1 for n, (x, y) in enumerate(pairs) if x.alt != y.alt]
    clipped = [n + 1 for n, y in enumerate(b) if y.para_exact_spacing]
    linked = [n + 1 for n, y in enumerate(b) if y.linked]
    floating = [n + 1 for n, y in enumerate(b) if y.floating]
    root = _xml(output, "word/settings.xml")
    no_compress = root is not None and root.find(_w("doNotAutoCompressPictures")) is not None

    def r(id_: str, title: str, bad: list[int], gate: bool, what: str) -> Result:
        return Result(
            id_,
            title,
            FAILED if bad else PASSED,
            gate,
            f"{what}: {', '.join(map(str, bad[:12]))}" if bad else "",
        )

    res = [
        Result("6.1", "Count", PASSED if same_count else FAILED, True, f"{len(a)} → {len(b)}"),
        r("6.2", "Same files", files, True, "image file changed"),
        r("6.3", "Position", moved, True, "image moved"),
        r("6.4", "No distortion", distorted, True, "aspect ratio or crop changed"),
        r(
            "6.5.1" if ctx.mode != "ebook" else "6.5.2",
            "Fits",
            too_wide,
            False,
            f"wider than the text area ({text_w:.2f} cm)",
        ),
        r("6.7", "Embedded", linked, False, "only linked"),
        Result(
            "6.8",
            "No recompression",
            PASSED if no_compress else FAILED,
            False,
            "Word's 'compress pictures' is " + ("off" if no_compress else "on"),
        ),
        r("6.9", "Not clipped", clipped, False, "image in a paragraph with exact line spacing"),
        r(
            "6.10",
            "Anchoring",
            floating if ctx.mode == "ebook" else [],
            False,
            "floating image in the e-book",
        ),
        r("6.11", "Alt text", alt, True, "alt text changed"),
    ]
    return res


def check_objects(original: Path, output: Path) -> Result:
    def objs(p: Path) -> Counter[str]:
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            root = etree.fromstring(z.read("word/document.xml"))
        xml = etree.tostring(root)
        return Counter(
            {
                "ink": sum(1 for n in names if n.startswith("word/ink/") and n.endswith(".xml")),
                "charts": sum(1 for n in names if re.fullmatch(r"word/charts/chart\d+\.xml", n)),
                "OLE": len(root.findall(f".//{_w('object')}")),
                "VML": len(root.findall(f".//{_w('pict')}")),
                "SmartArt": xml.count(b"drawingml/2006/diagram"),
            }
        )

    a, b = objs(original), objs(output)
    return Result(
        "6.12",
        "Other objects",
        PASSED if a == b else FAILED,
        True,
        f"original {dict(+a)}, output {dict(+b)}",
    )


# --- tables -----------------------------------------------------------------


def check_tables(orig: docxread.Doc, out: docxread.Doc, ctx: Context) -> list[Result]:
    a, b = orig.tables, out.tables
    shape = [
        n + 1
        for n, (x, y) in enumerate(zip(a, b, strict=False))
        if (x.rows, x.cols) != (y.rows, y.cols)
    ]
    cells = [
        n + 1
        for n, (x, y) in enumerate(zip(a, b, strict=False))
        if [norm(p.text) for p in x.paragraphs] != [norm(p.text) for p in y.paragraphs]
    ]
    pg = ctx.layout["page"]
    text_w = pg["trim_cm"][0] - pg["margins_cm"]["inside"] - pg["margins_cm"]["outside"]
    wide = [n + 1 for n, y in enumerate(b) if y.width_cm and y.width_cm > text_w + 0.01]
    header = [n + 1 for n, y in enumerate(b) if y.rows > 1 and not y.header_repeat]
    nested = sum(t.nested for t in b)
    return [
        Result(
            "8.1", "Count", PASSED if len(a) == len(b) else FAILED, True, f"{len(a)} → {len(b)}"
        ),
        Result(
            "8.2", "Shape", FAILED if shape else PASSED, True, f"changed: {shape}" if shape else ""
        ),
        Result(
            "8.3",
            "Cell content",
            FAILED if cells else PASSED,
            True,
            f"changed: {cells}" if cells else "",
        ),
        Result(
            "8.4",
            "Header row",
            FAILED if header and ctx.mode != "ebook" else PASSED,
            False,
            f"header row not set to repeat: {header}" if header and ctx.mode != "ebook" else "",
        ),
        Result(
            "8.5.1" if ctx.mode != "ebook" else "8.5.2",
            "Fits",
            FAILED if wide and ctx.mode != "ebook" else PASSED,
            False,
            f"wider than the text area: {wide}" if wide else "",
        ),
        Result(
            "8.7",
            "Nested tables",
            PASSED,
            False,
            f"{nested} nested table(s) — reported" if nested else "",
        ),
    ]


# --- notes and links ----------------------------------------------------------


def check_notes(orig: docxread.Doc, out: docxread.Doc) -> list[Result]:
    def refs(doc: docxread.Doc) -> list[str]:
        out_ = []
        for p in doc.all_paragraphs():
            if p.footnote_refs:
                words = p.text.split()
                out_.append(" ".join(words[:6]))
        return out_

    same_text = orig.footnotes == out.footnotes and orig.endnotes == out.endnotes
    pos_a, pos_b = refs(orig), refs(out)
    n_a = len(orig.footnotes) + len(orig.endnotes)
    n_b = len(out.footnotes) + len(out.endnotes)
    return [
        Result("9.1", "Count", PASSED if n_a == n_b else FAILED, True, f"{n_a} → {n_b}"),
        Result("9.2", "Text", PASSED if same_text else FAILED, True),
        Result(
            "9.3",
            "Position",
            PASSED if pos_a == pos_b else FAILED,
            True,
            f"{len(pos_a)} paragraphs with a note mark → {len(pos_b)}",
        ),
    ]


def check_links(orig: docxread.Doc, out: docxread.Doc, ctx: Context) -> list[Result]:
    a = [h for p in orig.all_paragraphs() for h in p.hyperlinks if h not in ctx.removed_links]
    b = [h for p in out.all_paragraphs() for h in p.hyperlinks]
    return [
        Result(
            "10.1",
            "Hyperlinks",
            PASSED if a == b else FAILED,
            True,
            f"{len(a)} → {len(b)}"
            + (
                " (removed on purpose: " + ", ".join(sorted(ctx.removed_links)) + ")"
                if ctx.removed_links
                else ""
            ),
            [] if a == b else _seq_diff(a, b),
        )
    ]


def check_references(output: Path) -> list[Result]:
    root = _xml(output)
    text = "".join(t.text or "" for t in root.iter(_w("t")))
    broken = sum(
        text.count(s)
        for s in (
            "Error! Reference source not found",
            "Fehler! Verweisquelle konnte nicht gefunden werden",
        )
    )
    marks = {b.get(_w("name")) for b in root.iter(_w("bookmarkStart"))}
    anchors = [h.get(_w("anchor")) for h in root.iter(_w("hyperlink")) if h.get(_w("anchor"))]
    refs = re.findall(
        r"(?:REF|PAGEREF)\s+(\S+)", "".join(i.text or "" for i in root.iter(_w("instrText")))
    )
    missing = sorted({x for x in anchors + refs if x not in marks})
    return [
        Result(
            "10.3",
            "Internal references",
            FAILED if broken else PASSED,
            False,
            f"{broken} broken reference text(s)" if broken else "",
        ),
        Result(
            "10.4",
            "Bookmark targets",
            FAILED if missing else PASSED,
            False,
            f"missing: {missing[:8]}" if missing else f"{len(anchors) + len(refs)} internal links",
        ),
    ]


# --- file integrity -----------------------------------------------------------


def check_valid(output: Path) -> list[Result]:
    problems: list[str] = []
    try:
        with zipfile.ZipFile(output) as z:
            names = set(z.namelist())
            ct = etree.fromstring(z.read("[Content_Types].xml"))
            defaults = {(d.get("Extension") or "").lower() for d in ct if d.get("Extension")}
            overrides = {(o.get("PartName") or "").lstrip("/") for o in ct if o.get("PartName")}
            for n in names:
                if n.endswith(".xml") or n.endswith(".rels"):
                    etree.fromstring(z.read(n))
            for n in names:
                ext = n.rsplit(".", 1)[-1].lower()
                if not n.endswith("/") and n not in overrides and ext not in defaults:
                    problems.append(f"no content type for {n}")
            rel_files = [n for n in names if n.endswith(".rels")]
            for rf in rel_files:
                base = rf.replace("_rels/", "").removesuffix(".rels")
                folder = base.rsplit("/", 1)[0] if "/" in base else ""
                for rel in etree.fromstring(z.read(rf)):
                    if rel.get("TargetMode") == "External":
                        continue
                    t = rel.get("Target") or ""
                    path = (
                        t.lstrip("/") if t.startswith("/") else (f"{folder}/{t}" if folder else t)
                    )
                    parts: list[str] = []
                    for seg in path.split("/"):
                        if seg == "..":
                            if parts:
                                parts.pop()
                        elif seg and seg != ".":
                            parts.append(seg)
                    if "/".join(parts) not in names:
                        problems.append(f"{rf}: target {t} missing")
            doc = etree.fromstring(z.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as exc:
        return [Result("14.2", "Valid files", FAILED, False, f"does not parse: {exc}")]
    ids = [d.get("id") for d in doc.iter(f"{{{WP}}}docPr")]
    marks = [b.get(_w("id")) for b in doc.iter(_w("bookmarkStart"))]
    dup_ids = [k for k, v in Counter(ids).items() if v > 1]
    dup_marks = [k for k, v in Counter(marks).items() if v > 1]
    return [
        Result("14.2.1", "Parses without errors", PASSED, False),
        Result(
            "14.2.2",
            "Internal references to parts resolve",
            FAILED if any("target" in p for p in problems) else PASSED,
            False,
            "; ".join(p for p in problems if "target" in p)[:300],
        ),
        Result(
            "14.2.3",
            "Content types listed",
            FAILED if any("content type" in p for p in problems) else PASSED,
            False,
            "; ".join(p for p in problems if "content type" in p)[:300],
        ),
        Result(
            "14.2.4",
            "Unique drawing and bookmark IDs",
            FAILED if dup_ids or dup_marks else PASSED,
            False,
            f"duplicate drawing ids {dup_ids[:5]}, bookmark ids {dup_marks[:5]}"
            if dup_ids or dup_marks
            else "",
        ),
    ]


KNOWN_BODY_TAGS = {
    "p",
    "tbl",
    "sectPr",
    "sdt",
    "bookmarkStart",
    "bookmarkEnd",
    "customXml",
    "moveFromRangeStart",
    "moveFromRangeEnd",
    "moveToRangeStart",
    "moveToRangeEnd",
    "permStart",
    "permEnd",
    "proofErr",
    "commentRangeStart",
    "commentRangeEnd",
}


def check_coverage(original: Path) -> Result:
    """14.3: every kind of top-level element in the original is one the checker reads."""
    root = _xml(original)
    body = root.find(_w("body"))
    unknown = sorted(
        {
            etree.QName(el).localname
            for el in body
            if etree.QName(el).localname not in KNOWN_BODY_TAGS
        }
    )
    return Result(
        "14.3",
        "Checker coverage",
        FAILED if unknown else PASSED,
        False,
        f"not checked: {unknown}" if unknown else "every top-level element is known",
    )


# --------------------------------------------------------------------------- #
# Run
# --------------------------------------------------------------------------- #


def run(
    original: Path,
    output: Path,
    ctx: Context,
    expected_headings: list[tuple[int, str]],
    styled: set[str],
) -> list[Result]:
    """All built checks for one output. `expected_headings` come from the
    approved outline; `styled` are paragraph texts whose look an agreed style
    sets (headings, captions)."""
    orig_doc, out_doc = docxread.read(original), docxread.read(output)
    so, sb = text_stream(original), text_stream(output)
    results: list[Result] = []
    results += check_text(so, sb, ctx)
    results.append(check_hidden(output))
    results += check_boxes_and_equations(original, output)
    results.append(check_no_added_breaks(original, output, ctx))
    results += check_emphasis(orig_doc, out_doc, styled, ctx)
    results.append(check_symbol_fonts(orig_doc, out_doc))
    results += check_structure(expected_headings, out_doc)
    results += check_lists(orig_doc, out_doc)
    results += check_images(original, output, ctx)
    results.append(check_objects(original, output))
    results += check_tables(orig_doc, out_doc, ctx)
    results += check_notes(orig_doc, out_doc)
    results += check_links(orig_doc, out_doc, ctx)
    results += check_references(output)
    results += check_valid(output)
    results.append(check_coverage(original))
    return results


def gate_ok(results: list[Result]) -> bool:
    """14.8: nothing goes out while any [gate] check failed or could not run."""
    return all(r.status == PASSED for r in results if r.gate)
