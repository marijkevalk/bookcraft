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
import itertools
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

from book_susanne import docxread
from book_susanne.structure import join_soft_breaks, norm, quote_spans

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

# Every check of Appendix A (id, title, gate) — generated from PRD.md; keep in sync.
CATALOG: list[tuple[str, str, bool]] = [
    ("1.1", "Word sequence", True),
    ("1.2", "Characters", True),
    ("1.3", "Counts", True),
    ("1.4", "Numbers", True),
    ("1.5", "Paragraph order", True),
    ("1.6", "Hidden content", True),
    ("1.7", "Text in boxes and shapes", True),
    ("1.8", "Equations", True),
    ("1.9", "Existing fields", True),
    ("1.10", "Content controls and bookmarks", True),
    ("1.11", "Original headers and footers", True),
    ("1.12", "No added breaks or hyphens", True),
    ("2.1", "Italic", True),
    ("2.2", "Bold", True),
    ("2.3", "Underline and strikethrough", True),
    ("2.4", "Superscript and subscript", True),
    ("2.5", "Capitals and small caps", True),
    ("2.6", "Colour and highlighting", False),
    ("2.7", "Symbol and equation fonts", True),
    ("2.8", "Glyph coverage", False),
    ("3.1", "Heading decisions", False),
    ("3.2", "Heading text", True),
    ("3.3", "Numbering logic", False),
    ("3.4", "Possibly missed headings", False),
    ("3.5", "Two-line headings", False),
    ("3.6", "Chapter count", False),
    ("3.7", "Book-part order", True),
    ("3.8", "Clean headings", False),
    ("4.1", "Table of contents", False),
    ("4.2", "List of figures", False),
    ("4.3", "List of tables", False),
    ("4.4", "Up to date", False),
    ("4.5", "Placement and titles", False),
    ("4.6", "E-book", False),
    ("4.7", "Typed table of contents", False),
    ("5.1", "Items", True),
    ("5.2", "Numbering", True),
    ("5.3", "Consistency", False),
    ("6.1", "Count", True),
    ("6.2", "Same files", True),
    ("6.3", "Position", True),
    ("6.4", "No distortion", True),
    ("6.5", "Fits", False),
    ("6.6", "Resolution", False),
    ("6.7", "Embedded", False),
    ("6.8", "No recompression", False),
    ("6.9", "Not clipped", False),
    ("6.10", "Anchoring", False),
    ("6.11", "Alt text", True),
    ("6.12", "Other objects", True),
    ("6.13", "Legibility", False),
    ("6.14", "Colour", False),
    ("7.1", "One caption each", False),
    ("7.2", "Caption text", True),
    ("7.3", "Figure numbering", False),
    ("7.4", "Table numbering", False),
    ("7.5", "Number conflicts", False),
    ("7.6", "Labels", False),
    ("7.7", "Caption position", False),
    ("7.8", "In-text references", False),
    ("8.1", "Count", True),
    ("8.2", "Shape", True),
    ("8.3", "Cell content", True),
    ("8.4", "Header row", False),
    ("8.5", "Fits", False),
    ("8.6", "Rows", False),
    ("8.7", "Nested tables", False),
    ("8.8", "Uniform style", False),
    ("9.1", "Count", True),
    ("9.2", "Text", True),
    ("9.3", "Position", True),
    ("9.4", "Numbering", False),
    ("10.1", "Hyperlinks", True),
    ("10.2", "Reachable", False),
    ("10.3", "Internal references", False),
    ("10.4", "Bookmark targets", False),
    ("11.1", "Page size", False),
    ("11.2", "Margins", False),
    ("11.3", "Fonts", False),
    ("11.4", "Specified styles", False),
    ("11.5", "Other styles", False),
    ("11.6", "Keeping together", False),
    ("11.7", "Leftover manual formatting", False),
    ("11.8", "Spacing", False),
    ("11.9", "Pages", False),
    ("11.10", "Headers and footers", False),
    ("11.11", "Hyphenation", False),
    ("11.12", "Compatibility", False),
    ("11.13", "Paperback vs hardcover", False),
    ("12.1", "Page count", False),
    ("12.2", "KDP inside margin", False),
    ("12.3", "Page breaks", False),
    ("12.4", "Blank space", False),
    ("12.5", "Nothing cut off or overlapping", False),
    ("12.6", "Fonts", False),
    ("12.7", "Previews", False),
    ("13.1", "No print elements", False),
    ("13.2", "Clean paragraphs", False),
    ("13.3", "Links", False),
    ("13.4", "Images", False),
    ("13.5", "No text boxes", False),
    ("13.6", "Heading order", False),
    ("13.7", "Page-number references", False),
    ("13.8", "No print page setup", False),
    ("13.9", "Reader's choice", False),
    ("14.1", "Original unchanged", True),
    ("14.2", "Valid files", False),
    ("14.3", "Checker coverage", False),
    ("14.4", "Reproducible", False),
    ("14.5", "File names", False),
    ("14.6", "What goes out", False),
    ("14.7", "Delivery complete", False),
    ("14.8", "Delivery gate", True),
    ("15.1", "Headings per level", False),
    ("15.2", "Captions", False),
    ("15.3", "Body text", False),
    ("15.4", "Lists", False),
    ("15.5", "Tables", False),
    ("15.6", "Footnotes", False),
    ("15.7", "Bold and italic differences", False),
    ("15.8", "After formatting", False),
    ("15.9", "Quote blocks", False),
    ("15.10", "List blocks", False),
    ("15.11", "Heading space", False),
    ("16.1", "Tag", False),
    ("16.2", "Found", False),
    ("16.3", "Everywhere", False),
    ("16.4", "Nothing else", False),
    ("16.5", "Asked, not guessed", False),
]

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
    # images swapped on purpose (F7, 0.10): original sha256 → the delivered file's
    swapped_images: dict[str, str] = field(default_factory=dict)
    # headings whose number gap became a tab for the hanging indent (0.15)
    number_tabs: set[str] = field(default_factory=set)
    # headings whose trailing colon was removed on purpose (0.21): norm original text
    colon_headings: set[str] = field(default_factory=set)
    # attribution lines the e-book split out of their quote list item
    attr_tails: set[str] = field(default_factory=set)
    # quotes the formatter set in italics (0.23): norm original text
    quote_italics: set[str] = field(default_factory=set)
    # caption sources the formatter split off at the caption's own line break
    # (0.16): norm source text. A source already separate in the manuscript
    # is not rejoined (2026-12-05 — the author's v2 came from our output)
    split_sources: set[str] = field(default_factory=set)


# --------------------------------------------------------------------------- #
# The checker's own text reader
# --------------------------------------------------------------------------- #


@dataclass
class StreamPara:
    text: str
    style: str
    in_table: bool
    list_item: bool = False  # a real Word list (numPr): keeps its breaks in the e-book
    italic: bool = False  # all-italic (a quote or letter line): keeps its breaks too
    # for each manual line break, whether its run is italic (0.26 skips those)
    break_italics: list[bool] = field(default_factory=list)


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
    brk_ital: list[bool] = []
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
                brk_ital = []
                ps = el.find(f"{_w('pPr')}/{_w('pStyle')}")
                style = ps.get(_w("val")) if ps is not None else ""
                listed = el.find(f"{_w('pPr')}/{_w('numPr')}") is not None or bool(
                    re.match(r"^List", style or "")  # numbering can live in the style
                )
            elif skip_depth == 0 and not GENERATED_STYLE.match(style or ""):
                runs = [
                    r
                    for r in el.iter(_w("r"))
                    if "".join(t.text or "" for t in r.iter(_w("t"))).strip()
                ]
                ital = bool(runs) and all(
                    r.find(f"{_w('rPr')}/{_w('i')}") is not None for r in runs
                )
                out.append(
                    StreamPara("".join(buf), style or "", table_depth > 0, listed, ital, brk_ital)
                )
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
            run_el = el.getparent()
            brk_ital.append(
                run_el is not None
                and etree.QName(run_el).localname == "r"
                and run_el.find(f"{_w('rPr')}/{_w('i')}") is not None
            )
        elif tag == "noBreakHyphen":
            buf.append("‑")
        elif tag == "softHyphen":
            buf.append("­")
        elif tag == "sym":
            with contextlib.suppress(ValueError):
                buf.append(chr(int(el.get(_w("char")) or "", 16)))
    return out


def split_source(style: str) -> bool:
    """A caption's source the formatter split off at its line break (style name or id)."""
    return style.replace(" ", "").lower() == "bscaptionsource"


def _paras(stream: list[StreamPara], ctx: Context, original: bool) -> list[str]:
    """Paragraph texts that must match: removed-on-purpose ones dropped from the
    original; empty ones dropped (0.3); line breaks split in the e-book (0.5)."""
    out: list[str] = []
    remove = Counter(ctx.removed_paragraphs) if original else Counter()
    for p in stream:
        t = p.text
        if original and "\n" in t and not p.in_table:
            # the formatter joined the author's stray mid-sentence breaks
            # (0.26); the same shared rule canonicalises the original
            t = join_soft_breaks(t, p.break_italics)
        if remove[norm(t)] > 0:
            remove[norm(t)] -= 1
            continue
        if original and norm(t) in ctx.colon_headings:
            t = t.rstrip().rstrip(":")  # the heading's trailing colon was removed (0.21)
        if ctx.mode == "ebook" and original and not p.list_item and not p.italic:
            out.extend(x for x in t.split("\n") if x.strip())
        elif (
            ctx.mode == "ebook"
            and original
            and p.list_item
            and "\n" in t
            and norm(t.rsplit("\n", 1)[1]) in ctx.attr_tails
        ):
            # the attribution tail stepped out of the item (2026-12-02)
            head, tail = t.rsplit("\n", 1)
            if head.strip():
                out.append(head)
            if tail.strip():
                out.append(tail)
        elif (
            not original
            and out
            and split_source(p.style)
            and ctx.mode != "ebook"
            and norm(t) in ctx.split_sources
        ):
            out[-1] = f"{out[-1]}\n{t}"  # a caption's source: the original's line break (0.16)
        elif t.strip():
            out.append(t)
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
    gb = []
    for t in b:
        gaps = _gaps(t)
        if gaps and gaps[0] == "tab" and norm(t) in ctx.number_tabs:
            gaps[0] = "space"
        gb.extend(gaps)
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
    # e-book: breaks outside list items become paragraph breaks (0.5), so none
    # may be added; list items keep theirs (2026-11-30)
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


def generated(p: docxread.Para) -> bool:
    """A paragraph the tool generated (table of contents, lists, their titles)."""
    name = p.style.lower()
    return name.startswith(("toc ", "table of figures", "bs gen"))


def _char_flags(
    doc: docxread.Doc,
    removed: list[str],
    colon_headings: set[str] | frozenset[str] = frozenset(),
    quote_italics: set[str] | frozenset[str] = frozenset(),
) -> list[tuple[str, frozenset[str]]]:
    """(character, flags) for every non-whitespace character of the body text,
    in order — paragraphs removed on purpose left out (first occurrence each);
    a heading's removed trailing colon (0.21) left out too."""
    out: list[tuple[str, frozenset[str]]] = []
    remove = Counter(removed)
    for p in doc.all_paragraphs():
        if generated(p):
            continue
        key = norm(p.text)
        if remove[key] > 0:
            remove[key] -= 1
            continue
        chars = [(ch, flags) for text, flags, _font in p.runs for ch in text if not ch.isspace()]
        if key in colon_headings and chars and chars[-1][0] == ":":
            chars.pop()
        if key in quote_italics:
            # the quotation was set in italics on purpose (0.23): lift the
            # original the same way, so only real differences remain
            nws = [n for n, ch in enumerate(p.text) if not ch.isspace()]
            pos_of = {raw: k for k, raw in enumerate(nws)}
            for i, j in quote_spans(p.text):
                for raw in range(i, j):
                    k = pos_of.get(raw)
                    if k is not None and k < len(chars):
                        ch, fl = chars[k]
                        chars[k] = (ch, frozenset(fl | {"italic"}))
        out.extend(chars)
    return out


def check_emphasis(
    orig: docxread.Doc, out: docxread.Doc, styled: set[str], ctx: Context
) -> list[Result]:
    """Emphasis on exactly the same characters. `styled` are paragraph texts
    whose look is set by an agreed style (headings, captions) — their bold is
    the style's, so only italic, underline, super/subscript and caps count there."""
    a = _char_flags(orig, ctx.removed_paragraphs, ctx.colon_headings, ctx.quote_italics)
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
        if generated(p):
            continue
        n = sum(1 for text, _, _ in p.runs for ch in text if not ch.isspace())
        if norm(p.text) in styled:
            styled_chars.update(range(pos, pos + n))
        pos += n
    for key, (title, names) in EMPHASIS.items():
        diffs = []
        for i, ((_ch, fa), (_, fb)) in enumerate(zip(a, b, strict=True)):
            check = names - ({"bold"} if i in styled_chars else set())
            if "link" in fa:
                check = check - {"underline"}  # link styling, not emphasis (Q22)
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
            if not generated(p)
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


def check_lists(orig: docxread.Doc, out: docxread.Doc, mode: str = "print") -> list[Result]:
    # in the e-book a line break inside an item became a new paragraph (0.5):
    # the item is then its first line; the rest is compared as text (1.1, 1.5)
    def first(t: str) -> str:
        return t.split("\n")[0] if mode == "ebook" else t

    # the formatter joined stray mid-sentence breaks inside items (0.26);
    # a break in an italic run stays, so both sides are canonicalised with
    # the same shared rule and compared modulo those joins
    a = [
        norm(first(join_soft_breaks(p.text)))
        for p in orig.all_paragraphs()
        if p.list_item and p.text.strip()
    ]
    b = [
        norm(first(join_soft_breaks(p.text)))
        for p in out.all_paragraphs()
        if p.list_item and p.text.strip()
    ]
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
    px: tuple[int, int] | None = None  # the file's pixels (None: not a bitmap)


WINDOW = 40  # characters of text on each side that pin an image's position


def _pixels(data: bytes) -> tuple[int, int] | None:
    from io import BytesIO

    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(BytesIO(data)) as im:
            return (int(im.size[0]), int(im.size[1]))
    except (UnidentifiedImageError, OSError, ValueError):
        return None


def _images(path: Path) -> list[_Img]:
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        rels = etree.fromstring(z.read("word/_rels/document.xml.rels"))
        targets = {str(r.get("Id")): str(r.get("Target") or "") for r in rels}
        blobs = {}
        pixels: dict[str, tuple[int, int] | None] = {}
        for rid, target in targets.items():
            name = "word/" + target if not target.startswith("/") else target.lstrip("/")
            if name in z.namelist():
                data = z.read(name)
                blobs[rid] = hashlib.sha256(data).hexdigest()
                pixels[rid] = _pixels(data)
    paras = [p for p in root.iter(_w("p"))]
    # Where an image sits = the text right before and after it, in one
    # whitespace-collapsed stream: splitting or joining paragraphs around it
    # (a caption's source, an image out of a caption) does not move it.
    tree = root.getroottree()
    stream: list[str] = []
    offsets: dict[str, int] = {}
    size = 0
    for p in paras:
        ps = p.find(f"{_w('pPr')}/{_w('pStyle')}")
        if ps is not None and GENERATED_STYLE.match(str(ps.get(_w("val")))):
            continue  # generated lists and contents are not the book's text
        for e in p.iter(_w("t"), _w("tab"), _w("br"), _w("drawing")):
            if e.tag == _w("drawing"):
                offsets.setdefault(tree.getpath(e), size)
                continue
            piece = (e.text or "") if e.tag == _w("t") else " "
            stream.append(piece)
            size += len(piece)
        stream.append(" ")
        size += 1
    full = "".join(stream)

    def around(d: Any) -> tuple[str, str]:
        off = offsets.get(tree.getpath(d), 0)
        return norm(full[:off])[-WINDOW:], norm(full[off:])[:WINDOW]

    out = []
    for p in paras:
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
            before, after = around(d)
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
                    pixels.get(embed or ""),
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
        if y.sha != ctx.swapped_images.get(x.sha, x.sha)  # the original, or exactly its swap
    ]
    moved = [n + 1 for n, (x, y) in enumerate(pairs) if (x.before, x.after) != (y.before, y.after)]

    def swapped_ok(y: _Img) -> bool:
        """A swapped image is shown in its own shape, uncropped."""
        return (
            y.px is not None
            and y.px[1] > 0
            and abs(y.ratio - y.px[0] / y.px[1]) <= 0.01 * y.ratio
            and not y.crop
        )

    distorted = [
        n + 1
        for n, (x, y) in enumerate(pairs)
        if (
            not swapped_ok(y)
            if x.sha in ctx.swapped_images
            else (abs(x.ratio - y.ratio) > 0.002 or x.crop != y.crop)
        )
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


def _cell_text(cell: Any, mode: str) -> list[str]:
    """A cell's paragraphs — joined in the e-book, where line breaks became
    paragraph breaks (0.5)."""
    texts = [norm(p.text) for p in cell.paragraphs]
    return [norm(" ".join(texts))] if mode == "ebook" else texts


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
        if _cell_text(x, ctx.mode) != _cell_text(y, ctx.mode)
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
    ours = ("_Toc_bs_", "_Fig_bs_")
    a = [
        h
        for p in orig.all_paragraphs()
        for h in p.hyperlinks
        if h not in ctx.removed_links and not h.startswith(ours)
    ]
    b = [
        h
        for p in out.all_paragraphs()
        if not generated(p)
        for h in p.hyperlinks
        # links to our own bookmarks: the contents and the clickable chapter
        # references (0.24) — not the manuscript's links
        if not h.startswith(ours)
    ]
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
    results += check_lists(orig_doc, out_doc, ctx.mode)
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


# --------------------------------------------------------------------------- #
# Layout checks on the formatted file (sections 4, 11, 12, 13)
# --------------------------------------------------------------------------- #


def _style_size(doc: Any, name: str) -> float | None:
    try:
        st = doc.styles[name]
    except KeyError:
        return None
    return st.font.size.pt if st.font.size is not None else None


def check_toc(
    output: Path,
    expected: list[tuple[int, str]],
    ctx: Context,
    rendered: bool = True,
    depth: int = 2,
) -> list[Result]:
    """4.1 entries equal the headings; 4.4 page numbers filled; 4.6 e-book links."""
    doc = docxread.read(output)
    entries = []
    numbers_missing = 0
    unnumbered: list[str] = []
    linked = 0
    for p in doc.paragraphs:
        name = p.style.lower()
        if name == "table of figures" and ctx.mode != "ebook" and p.text.strip():
            parts = p.text.rsplit("\t", 1)
            if len(parts) < 2 or not parts[1].strip().isdigit():
                numbers_missing += 1  # not found in the rendering: no number, never a guess
                unnumbered.append(norm(parts[0])[:70])
        if name in ("toc 1", "toc 2", "toc 3"):
            text = p.text
            parts = text.rsplit("\t", 1)
            title = norm(parts[0])
            if ctx.mode != "ebook" and (len(parts) < 2 or not parts[1].strip().isdigit()):
                numbers_missing += 1
                unnumbered.append(title[:70])
            entries.append((int(name.split()[-1]), title))
            linked += 1 if p.hyperlinks else 0
    want = [(lv, t) for lv, t in expected if lv <= depth]
    res = [
        Result(
            "4.1",
            "Table of contents",
            PASSED if entries == want else FAILED,
            False,
            f"{len(entries)} entries, {len(want)} headings",
            [] if entries == want else _seq_diff([t for _, t in want], [t for _, t in entries]),
        )
    ]
    if ctx.mode != "ebook":
        if not rendered:
            res.append(
                Result(
                    "4.4",
                    "Up to date",
                    NOT_RUN,
                    False,
                    "not rendered: no page numbers to fill in "
                    "(Word fills them in when it opens the file)",
                )
            )
        else:
            res.append(
                Result(
                    "4.4",
                    "Up to date",
                    FAILED if numbers_missing else PASSED,
                    False,
                    f"{numbers_missing} entries (contents or lists) without a page number"
                    if numbers_missing
                    else "page numbers filled in from the rendering",
                    unnumbered[:8],
                )
            )
    else:
        ok = linked == len(entries) and numbers_missing == 0
        res.append(
            Result(
                "4.6",
                "E-book",
                PASSED if ok else FAILED,
                False,
                f"{linked} of {len(entries)} entries are links",
            )
        )
    return res


def spacing_paragraphs(output: Path) -> int:
    """Empty paragraphs used as spacing: no text and nothing else in them (an
    image, text box, equation, field or note mark counts as content). Exempt
    (2026-11-30): the front matter before the table of contents or the first
    heading, and italic blank lines — both keep the manuscript's own layout."""
    root = _xml(output)
    objects = (
        _w("drawing"),
        _w("pict"),
        _w("object"),
        _w("fldChar"),
        _w("sectPr"),
        f"{{{M}}}oMath",
        _w("footnoteReference"),
    )
    empty = 0
    book_started = False
    for p_el in root.find(_w("body")).iter(_w("p")):
        ps0 = p_el.find(f"{_w('pPr')}/{_w('pStyle')}")
        sid = str(ps0.get(_w("val"))) if ps0 is not None else ""
        if sid.lower().startswith(("heading", "berschrift", "bsregistertitle", "toc")):
            book_started = True
        if "".join(x.text or "" for x in p_el.iter(_w("t"))).strip():
            continue
        if not book_started:
            continue  # front matter keeps its blank-line layout (0.3)
        if any(i.get(_w("val")) not in ("0", "false") for i in p_el.iter(_w("i"))):
            continue  # italic blank lines are display (letters), kept on purpose
        if any(p_el.find(f".//{o}") is not None for o in objects):
            continue
        ps = p_el.find(f"{_w('pPr')}/{_w('pStyle')}")
        if ps is not None and str(ps.get(_w("val"))).startswith("BSGen"):
            continue
        if any(a.tag in (_w("txbxContent"), _w("tc")) for a in p_el.iterancestors()):
            continue  # text boxes and table cells may be empty
        empty += 1
    return empty


def check_print_layout(output: Path, ctx: Context) -> list[Result]:
    from docx import Document

    doc = Document(str(output))
    pg = ctx.layout["page"]
    m = pg["margins_cm"]
    res: list[Result] = []
    bad_size, bad_margin = [], []
    for n, s in enumerate(doc.sections):
        w, h = (s.page_width or 0) / 360000, (s.page_height or 0) / 360000
        if abs(w - pg["trim_cm"][0]) > 0.01 or abs(h - pg["trim_cm"][1]) > 0.01:
            bad_size.append(f"section {n + 1}: {w:.2f} × {h:.2f} cm")
        got = [
            ((s.left_margin or 0) / 360000, m["inside"]),
            ((s.right_margin or 0) / 360000, m["outside"]),
            ((s.top_margin or 0) / 360000, m["top"]),
            ((s.bottom_margin or 0) / 360000, m["bottom"]),
        ]
        if any(abs(a - b) > 0.01 for a, b in got):
            bad_margin.append(f"section {n + 1}")
    settings = doc.settings.element
    mirror = settings.find(_w("mirrorMargins")) is not None
    res.append(
        Result("11.1", "Page size", FAILED if bad_size else PASSED, False, "; ".join(bad_size))
    )
    res.append(
        Result(
            "11.2",
            "Margins",
            FAILED if bad_margin or not mirror else PASSED,
            False,
            ("not mirrored; " if not mirror else "") + ", ".join(bad_margin),
        )
    )
    d = docxread.read(output)
    font = ctx.layout["font"]
    other: Counter[str] = Counter()
    for p in d.all_paragraphs():
        for text, _flags, f in p.runs:
            if (
                text.strip()
                and f
                and f != font
                and not f.lower().startswith(SYMBOL_FONTS)
                and f.lower() != "cambria math"
            ):
                other[f] += len(text.strip())
    res.append(
        Result(
            "11.3",
            "Fonts",
            FAILED if other else PASSED,
            False,
            f"other fonts: {dict(other)}" if other else f"all text in {font}",
        )
    )
    want = {
        "Heading 1": ctx.layout["chapter"]["size_pt"],
        "Heading 2": ctx.layout["subchapter"]["size_pt"],
        "Heading 3": ctx.layout["subheading"]["size_pt"],
    }
    wrong = [
        f"{k}: {_style_size(doc, k)} pt (want {v})"
        for k, v in want.items()
        if _style_size(doc, k) != v
    ]
    res.append(
        Result("11.4", "Specified styles", FAILED if wrong else PASSED, False, "; ".join(wrong))
    )
    keep = [k for k in want if not doc.styles[k].paragraph_format.keep_with_next]
    res.append(
        Result(
            "11.6",
            "Keeping together",
            FAILED if keep else PASSED,
            False,
            f"no keep-with-next: {keep}" if keep else "headings keep with the next text",
        )
    )
    kept = {str(i["text"]) for i in ctx.layout.get("manual_layout") or []}  # F13 "only here"
    manual = sum(
        1
        for p in d.paragraphs
        if p.direct_size
        and p.text.strip()  # an empty paragraph shows no formatting (11.8 covers spacing)
        and not p.style.lower().startswith(("caption", "bs source", "bs gen", "title"))
        and p.size not in (20.0, 16.0)
        and norm(p.text) not in kept
    )
    res.append(
        Result(
            "11.7",
            "Leftover manual formatting",
            PASSED if manual == 0 else FAILED,
            False,
            f"{manual} paragraphs with a size set by hand" if manual else "",
        )
    )
    empty = spacing_paragraphs(output)
    res.append(
        Result(
            "11.8",
            "Spacing",
            PASSED if empty == 0 else FAILED,
            False,
            f"{empty} empty paragraphs used as spacing" if empty else "",
        )
    )
    has_page = False
    doubled = 0
    for s in doc.sections:
        for foot in (s.footer, s.even_page_footer):
            if foot.is_linked_to_previous:
                continue
            fields = [
                i.text or ""
                for i in foot._element.iter(_w("instrText"))
                if (i.text or "").split()[:1] == ["PAGE"]
            ]
            fields += [
                f.get(_w("instr")) or ""
                for f in foot._element.iter(_w("fldSimple"))
                if (f.get(_w("instr")) or "").split()[:1] == ["PAGE"]
            ]
            has_page = has_page or bool(fields)
            doubled += len(fields) > 1
    res.append(
        Result(
            "11.9",
            "Pages",
            PASSED if has_page and not doubled else FAILED,
            False,
            "no page numbers"
            if not has_page
            else f"{doubled} footer(s) with more than one page number"
            if doubled
            else "one page number in each footer",
        )
    )
    hyph = settings.find(_w("autoHyphenation")) is not None
    res.append(Result("11.11", "Hyphenation", PASSED if hyph else FAILED, False))
    compat = any(
        cs.get(_w("name")) == "compatibilityMode" and cs.get(_w("val")) == "15"
        for cs in settings.iter(_w("compatSetting"))
    )
    res.append(Result("11.12", "Compatibility", PASSED if compat else FAILED, False))
    return res


def check_ebook(output: Path) -> list[Result]:
    from docx import Document

    doc = Document(str(output))
    d = docxread.read(output)
    # a footer holding only the page number is allowed (the Word review shows
    # pages; e-readers drop footers) — anything else in one is a print element
    footers = 0
    for sec in doc.sections:
        if sec.footer.is_linked_to_previous:
            continue
        texts = [
            fp.text.strip()
            for fp in sec.footer.paragraphs
            if fp.text.strip() and not fp.text.strip().isdigit()
        ]
        fields = sum(
            1
            for fp in sec.footer.paragraphs
            for i in fp._p.iter()
            if i.tag.endswith("}instrText") and "PAGE" in (i.text or "")
        )
        if texts or not fields:
            footers += 1
    breaks = sum(p.line_breaks for p in d.paragraphs if not p.list_item and not p.italic)
    empty = spacing_paragraphs(output)
    floating = sum(1 for p in d.all_paragraphs() for i in p.images if i.floating)
    boxes = d.objects.get("text boxes", 0)
    heads = [
        (int(m.group(2)), p.text)
        for p in d.paragraphs
        if (m := re.match(r"^(heading|überschrift)\s*(\d)", p.style.lower()))
    ]
    jumps = [
        f"“{norm(t)[:50]}” (level {b}) after level {a}"
        for (a, _), (b, t) in itertools.pairwise(heads)
        if b > a + 1
    ]
    skipped = len(jumps)
    mirror = doc.settings.element.find(_w("mirrorMargins")) is not None
    return [
        Result(
            "13.1",
            "No print elements",
            FAILED if footers else PASSED,
            False,
            f"{footers} footer(s) beyond a bare page number" if footers else "",
        ),
        Result(
            "13.2",
            "Clean paragraphs",
            FAILED if breaks or empty else PASSED,
            False,
            f"line breaks {breaks}, empty paragraphs {empty}",
        ),
        Result("13.4", "Images", FAILED if floating else PASSED, False, f"{floating} floating"),
        Result(
            "13.5",
            "No text boxes",
            PASSED,
            False,
            f"{boxes} text box(es) — reported" if boxes else "",
        ),
        Result(
            "13.6",
            "Heading order",
            FAILED if skipped else PASSED,
            False,
            f"{skipped} heading(s) skip a level — as in the manuscript" if skipped else "",
            jumps[:8],
        ),
        Result("13.8", "No print page setup", FAILED if mirror else PASSED, False),
    ]


def check_paperback(output: Path, ctx: Context) -> list[Result]:
    """The paperback deltas: mirrored pages on the profile's print margins —
    everything else is checked as the e-book it is (2026-12-05)."""
    from docx import Document

    doc = Document(str(output))
    pg = ctx.layout["page"]
    m = pg["margins_cm"]
    bad = []
    for n, s in enumerate(doc.sections):
        got = [
            ((s.page_width or 0) / 360000, pg["trim_cm"][0]),
            ((s.page_height or 0) / 360000, pg["trim_cm"][1]),
            ((s.left_margin or 0) / 360000, m["inside"]),
            ((s.right_margin or 0) / 360000, m["outside"]),
            ((s.top_margin or 0) / 360000, m["top"]),
            ((s.bottom_margin or 0) / 360000, m["bottom"]),
        ]
        if any(abs(a - b) > 0.01 for a, b in got):
            bad.append(f"section {n + 1}")
    mirror = doc.settings.element.find(_w("mirrorMargins")) is not None
    embed = doc.settings.element.find(_w("embedTrueTypeFonts")) is not None
    return [
        Result(
            "11.1",
            "Page size and margins",
            FAILED if bad else PASSED,
            False,
            "; ".join(bad) or f"{pg['trim_cm'][0]} × {pg['trim_cm'][1]} cm, print margins",
        ),
        Result(
            "11.2",
            "Mirrored pages",
            PASSED if mirror and embed else FAILED,
            False,
            "mirror margins + embedded fonts" if mirror and embed else "missing",
        ),
    ]


def check_rendered(pdf: Path | None, pages: int | None, ctx: Context) -> list[Result]:
    if pdf is None or pages is None:
        why = "not rendered"
        return [
            Result(i, t, NOT_RUN, False, why)
            for i, t in (("12.1", "Page count"), ("12.2", "KDP inside margin"), ("12.6", "Fonts"))
        ]
    from book_susanne import render

    inside = ctx.layout["page"]["margins_cm"]["inside"]
    need = None
    for lo, hi, inch in ctx.layout["kdp_inside_margin_in"]:
        if lo <= pages <= hi:
            need = inch * 2.54
    fonts = render.fonts_in(pdf)
    family = ctx.layout["font"].replace(" ", "").lower()
    # LibreOffice draws symbol-font characters (Wingdings, Symbol) and equations
    # with a stand-in when that font is not installed on the server; Word uses
    # the real font. Those stand-ins are listed, not counted as a problem.
    stand_ins = ("opensymbol", "freeserif", "liberationserif", "dejavu", "symbol")
    subs = sorted(f for f in fonts if family not in f.lower() and f.lower().startswith(stand_ins))
    other = sorted(f for f in fonts if family not in f.lower() and f not in subs)
    return [
        Result(
            "12.1",
            "Page count",
            PASSED,
            False,
            f"{pages} pages (LibreOffice; Word may differ slightly)",
        ),
        Result(
            "12.2",
            "KDP inside margin",
            PASSED if need is not None and inside >= need - 1e-9 else FAILED,
            False,
            f"minimum {need:.2f} cm for {pages} pages, the book uses {inside} cm"
            if need is not None
            else f"{pages} pages is outside KDP's table",
        ),
        Result(
            "12.6",
            "Fonts",
            FAILED if other else PASSED,
            False,
            f"other fonts in the PDF: {other}"
            if other
            else f"text set in {ctx.layout['font']}"
            + (f"; stand-ins for symbol/equation fonts: {subs}" if subs else ""),
        ),
    ]


def complete(results: list[Result], extra_reasons: dict[str, str] | None = None) -> list[Result]:
    """Every check of the catalogue appears: the ones without a result are
    'not run', with why — never silently left out."""
    have = {r.id for r in results}
    have_parent = {r.id.rsplit(".", 1)[0] for r in results if r.id.count(".") >= 2}
    out = list(results)
    for cid, title, gate in CATALOG:
        if cid in have or cid in have_parent:
            continue
        why = (extra_reasons or {}).get(cid, "not built yet")
        out.append(Result(cid, title, NOT_RUN, gate, why))

    def key(r: Result) -> tuple[int, ...]:
        return tuple(int(x) for x in r.id.split("."))

    return sorted(out, key=key)
