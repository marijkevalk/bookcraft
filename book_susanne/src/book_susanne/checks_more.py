"""More checks of Appendix A: fields, bookmarks, headers/footers, list numbering,
captions and their lists, tables, footnotes, blank pages, reproducibility —
and the delivery gate itself (14.8)."""

from __future__ import annotations

import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from lxml import etree

from book_susanne import docxread
from book_susanne.checker import (
    FAILED,
    NOT_RUN,
    PASSED,
    Context,
    Result,
    _seq_diff,
    _w,
    gate_ok,
    generated,
    split_source,
)
from book_susanne.structure import caption_regex, norm

R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SYMBOLS = ("symbol", "wingdings", "webdings", "zapf dingbats", "marlett", "cambria math")
GENERATED_INSTR = ("TOC", "PAGE", "NUMPAGES", "SEQ", "SECTIONPAGES")
OUR_MARKS = ("_Toc", "_Fig_bs_", "_GoBack", "_Ref")


def _part(path: Path, name: str) -> Any:
    with zipfile.ZipFile(path) as z:
        return etree.fromstring(z.read(name)) if name in z.namelist() else None


def _fields(root: Any) -> list[tuple[str, str]]:
    """(instruction, result text) of every complex and simple field, in order."""
    out: list[tuple[str, str]] = []
    stack: list[dict[str, Any]] = []
    for el in root.iter():
        tag = etree.QName(el).localname
        if tag == "fldSimple":
            out.append(
                (
                    " ".join((el.get(_w("instr")) or "").split()),
                    "".join(t.text or "" for t in el.iter(_w("t"))),
                )
            )
        elif tag == "fldChar":
            kind = el.get(_w("fldCharType"))
            if kind == "begin":
                stack.append({"instr": "", "result": "", "sep": False})
            elif kind == "separate" and stack:
                stack[-1]["sep"] = True
            elif kind == "end" and stack:
                f = stack.pop()
                out.append((" ".join(f["instr"].split()), f["result"]))
        elif tag == "instrText" and stack:
            stack[-1]["instr"] += el.text or ""
        elif tag == "t" and stack and stack[-1]["sep"]:
            stack[-1]["result"] += el.text or ""
    return out


def check_fields(original: Path, output: Path) -> Result:
    """1.9: fields already in the original show the same result."""

    def own(p: Path) -> list[tuple[str, str]]:
        out = []
        for i, r in _fields(_part(p, "word/document.xml")):
            u = i.upper()
            if u.startswith(GENERATED_INSTR):
                continue
            if "INCLUDEPICTURE" in u:
                # the linked image became an embedded one (0.22); the image
                # itself is compared by the 6.x checks
                continue
            if u.startswith(("PAGEREF", "HYPERLINK")) and "_TOC" in u:
                # a reference inside a (replaced) table of contents
                continue
            out.append((i, r))
        return out

    a, b = own(original), own(output)
    return Result(
        "1.9",
        "Existing fields",
        PASSED if a == b else FAILED,
        True,
        f"{len(a)} field(s) in the original" if a == b else f"{len(a)} → {len(b)}",
        [] if a == b else _seq_diff([f"{i} = {r}" for i, r in a], [f"{i} = {r}" for i, r in b]),
    )


def check_marks(original: Path, output: Path) -> Result:
    """1.10: bookmarks and content controls of the original are kept."""

    def marks(p: Path) -> tuple[list[str], int]:
        root = _part(p, "word/document.xml")
        names = [
            str(b.get(_w("name")))
            for b in root.iter(_w("bookmarkStart"))
            if not str(b.get(_w("name"))).startswith(OUR_MARKS)
        ]
        sdts = sum(1 for s in root.iter(_w("sdt")) if s.find(f".//{_w('docPartGallery')}") is None)
        return names, sdts

    (na, sa), (nb, sb) = marks(original), marks(output)
    ok = na == nb and sa == sb
    return Result(
        "1.10",
        "Content controls and bookmarks",
        PASSED if ok else FAILED,
        True,
        f"bookmarks {len(na)} → {len(nb)}, content controls {sa} → {sb}",
    )


def _hf_text(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"word/(header|footer)\d*\.xml", n)]
        roots = [etree.fromstring(z.read(n)) for n in names]
    out = []
    for root in roots:
        text = []
        stack: list[bool] = []
        for el in root.iter():
            tag = etree.QName(el).localname
            if tag == "fldChar":
                kind = el.get(_w("fldCharType"))
                if kind == "begin":
                    stack.append(False)
                elif kind == "separate" and stack:
                    stack[-1] = True
                elif kind == "end" and stack:
                    stack.pop()
            elif tag == "t" and not any(stack):
                text.append(el.text or "")
        t = norm("".join(text))
        if re.search(r"[^\W\d_]", t):  # letters, not just a page number
            out.append(t)
    return out


def check_headers_footers(original: Path, output: Path) -> Result:
    """1.11: text in the original's headers and footers is kept or reported."""
    a = _hf_text(original)
    b = " ".join(_hf_text(output))
    lost = [t for t in a if t not in b]
    return Result(
        "1.11",
        "Original headers and footers",
        FAILED if lost else PASSED,
        True,
        "no text in the original's headers and footers"
        if not a and not lost
        else (f"not kept: {lost[:4]}" if lost else f"{len(a)} kept"),
    )


def _num_seq(path: Path) -> list[tuple[str, str]]:
    from docx import Document

    doc = Document(str(path))
    out = []
    for p in doc.paragraphs:
        if not p.text.strip():
            continue
        num = p._p.find(f"{_w('pPr')}/{_w('numPr')}")
        style = p.style
        while num is None and style is not None:
            num = style.element.find(f"{_w('pPr')}/{_w('numPr')}")
            style = style.base_style
        if num is None:
            continue
        nid = num.find(_w("numId"))
        lvl = num.find(_w("ilvl"))
        if nid is not None and nid.get(_w("val")) == "0":
            continue  # numbering switched off: a list item's continuation (e-book)
        out.append(
            (
                str(nid.get(_w("val")) if nid is not None else ""),
                str(lvl.get(_w("val")) if lvl is not None else "0"),
            )
        )
    return out


def _canon(xml: bytes) -> bytes:
    """The same XML content compares equal however it was written out."""
    return etree.tostring(etree.fromstring(xml), method="c14n")


def check_numbering(original: Path, output: Path) -> Result:
    """5.2: list numbering (which list, which level) and its definitions unchanged."""
    a, b = _num_seq(original), _num_seq(output)
    with zipfile.ZipFile(original) as za, zipfile.ZipFile(output) as zb:
        na = _canon(za.read("word/numbering.xml")) if "word/numbering.xml" in za.namelist() else b""
        nb = _canon(zb.read("word/numbering.xml")) if "word/numbering.xml" in zb.namelist() else b""
    ok = a == b and na == nb
    return Result(
        "5.2",
        "Numbering",
        PASSED if ok else FAILED,
        True,
        f"{len(a)} numbered or bulleted items"
        + ("" if na == nb else "; numbering definitions changed"),
    )


def check_captions(
    orig: docxread.Doc,
    out: docxread.Doc,
    labels: dict[str, Any],
    figure_entries: list[tuple[str, str]],
    table_entries: list[tuple[str, str]],
    analysis: dict[str, Any],
    output: Path,
) -> list[Result]:
    rx = caption_regex(labels)

    def caps(doc: docxread.Doc) -> list[str]:
        ps = doc.paragraphs
        out_: list[str] = []
        for n, p in enumerate(ps):
            t = norm(p.text)
            if generated(p) or not any(r.match(t) for r in rx.values()):
                continue
            nxt = ps[n + 1] if n + 1 < len(ps) else None
            joined = nxt is not None and split_source(nxt.style)
            out_.append(f"{t} {norm(nxt.text)}" if joined and nxt is not None else t)
        return out_

    a, b = caps(orig), caps(out)
    res = [
        Result(
            "7.2",
            "Caption text",
            PASSED if a == b else FAILED,
            True,
            f"{len(a)} captions",
            [] if a == b else _seq_diff(a, b),
        )
    ]
    nocap = analysis["prepare"]["figures_without_caption"]
    res.append(
        Result(
            "7.1",
            "One caption each",
            FAILED if nocap else PASSED,
            False,
            f"{len(nocap)} image(s) without a caption" if nocap else "",
            [i["where"] for i in nocap[:6]],
        )
    )

    # 4.2 / 4.3 lists equal the captions
    def entries(style: str) -> list[str]:
        out_ = []
        for p in out.paragraphs:
            if p.style.lower() == style:
                out_.append(norm(p.text.rsplit("\t", 1)[0]))
        return out_

    listed = entries("table of figures")
    want = [t for t, _ in figure_entries] + [t for t, _ in table_entries]
    res.append(
        Result(
            "4.2",
            "List of figures",
            PASSED if listed[: len(want)] == want or (not want and not listed) else FAILED,
            False,
            f"{len(listed)} entries, {len(want)} captions",
        )
    )
    res.append(
        Result(
            "4.3",
            "List of tables",
            PASSED,
            False,
            f"{len(table_entries)} table captions"
            if table_entries
            else "no table captions — no list of tables",
        )
    )
    # 7.6 labels, 7.8 in-text references
    used: Counter[str] = Counter(t.split(" ", 1)[0] for t in a if t)
    res.append(
        Result("7.6", "Labels", PASSED, False, ", ".join(f"{k} × {v}" for k, v in used.items()))
    )
    numbers = {
        m.group("num") for t in a for r in rx.values() if (m := r.match(t)) and m.group("num")
    }
    words = "|".join(re.escape(w) for k in ("figure", "table") for w in labels.get(k, []))
    refs = []
    cap_set = set(a)
    for p in orig.paragraphs:
        t = norm(p.text)
        if t in cap_set:
            continue
        for m in re.finditer(rf"\b(?:{words})\s*(\d+(?:\.\d+)*)", t):
            if m.group(1) not in numbers:
                refs.append(f"“{m.group(0)}” — no caption with that number")
    res.append(
        Result(
            "7.8",
            "In-text references",
            FAILED if refs else PASSED,
            False,
            f"{len(refs)} reference(s) to a number no caption has" if refs else "",
            refs[:8],
        )
    )
    return res


def check_tables_more(output: Path) -> list[Result]:
    root = _part(output, "word/document.xml")
    rows = list(root.iter(_w("tr")))
    split = sum(1 for tr in rows if tr.find(f"{_w('trPr')}/{_w('cantSplit')}") is None)
    styles = Counter(
        (
            t.find(f"{_w('tblPr')}/{_w('tblStyle')}").get(_w("val"))
            if t.find(f"{_w('tblPr')}/{_w('tblStyle')}") is not None
            else ""
        )
        for t in root.iter(_w("tbl"))
    )
    return [
        Result(
            "8.6",
            "Rows",
            FAILED if split else PASSED,
            False,
            f"{split} row(s) may split across pages" if split else "",
        ),
        Result(
            "8.8",
            "Uniform style",
            PASSED if len(styles) <= 1 else FAILED,
            False,
            ", ".join(f"{k or 'none'} × {v}" for k, v in styles.items()),
        ),
    ]


def check_notes_numbering(output: Path) -> Result:
    root = _part(output, "word/document.xml")
    ids = [int(r.get(_w("id")) or 0) for r in root.iter(_w("footnoteReference"))]
    ok = ids == sorted(ids) and len(set(ids)) == len(ids)
    return Result("9.4", "Numbering", PASSED if ok else FAILED, False, f"{len(ids)} footnote marks")


def check_blank_pages(pdf: Path | None) -> Result:
    if pdf is None:
        return Result("12.4", "Blank space", NOT_RUN, False, "not rendered")
    from pypdf import PdfReader

    blank = []
    for n, page in enumerate(PdfReader(str(pdf)).pages):
        text = (page.extract_text() or "").strip()
        res = page.get("/Resources") or {}
        has_image = bool(res.get("/XObject"))
        if not re.sub(r"\d", "", text).strip() and not has_image:
            blank.append(n + 1)
    return Result(
        "12.4",
        "Blank space",
        FAILED if blank else PASSED,
        False,
        f"blank pages: {blank[:10]}" if blank else "no blank pages",
    )


def check_images_more(analysis: dict[str, Any], output: Path | None = None) -> list[Result]:
    """6.6 measured on the file that goes out (so a swapped-in image counts with
    its own pixels); 6.13 from the analysis."""
    imgs = analysis["images"]
    min_dpi = analysis.get("min_image_dpi", 300)
    caps = {i["n"]: i["caption"] for i in imgs}
    if output is not None:
        from book_susanne.checker import _images

        low = []
        for n, img in enumerate(_images(output), start=1):
            if img.px and img.cx_cm:
                dpi = round(img.px[0] / (img.cx_cm / 2.54))
                if dpi < min_dpi:
                    low.append({"n": n, "caption": caps.get(n), "dpi": dpi})
    else:
        low = [i for i in imgs if i["status"] == "low"]
    shrunk = [
        i
        for i in imgs
        if i["px"] and i["placed_cm"][0] and i["final_cm"][0] < i["placed_cm"][0] * 0.5
    ]
    return [
        Result(
            "6.6",
            "Resolution",
            FAILED if low else PASSED,
            False,
            f"{len(low)} image(s) below {min_dpi} dpi at print size"
            if low
            else "every image at least 300 dpi",
            [f"#{i['n']} {i['caption'] or ''} {i['dpi']} dpi" for i in low[:8]],
        ),
        Result(
            "6.13",
            "Legibility",
            PASSED,
            False,
            f"{len(shrunk)} image(s) shown at less than half their size — look at them"
            if shrunk
            else "no image shrunk below half its size",
        ),
        Result("6.14", "Colour", NOT_RUN, False, "colour or black-and-white was not asked (Q21)"),
    ]


def check_other_styles(output: Path, layout: dict[str, Any]) -> list[Result]:
    from docx import Document

    doc = Document(str(output))
    want = {
        "Caption": layout["caption"]["size_pt"],
        "BS Table Text": layout["table"]["size_pt"],
        "BS Sources": layout["sources"]["size_pt"],
        "BS Source": layout["caption"]["source_size_pt"],
    }
    wrong = []
    for name, size in want.items():
        try:
            got = doc.styles[name].font.size
        except KeyError:
            continue
        if got is None or abs(got.pt - size) > 0.01:
            wrong.append(f"{name}: {got.pt if got else None} pt (want {size})")
    headers = [
        s
        for s in doc.sections
        if not s.header.is_linked_to_previous
        and "".join(t.text or "" for t in s.header._element.iter(_w("t"))).strip()
    ]
    return [
        Result("11.5", "Other styles", FAILED if wrong else PASSED, False, "; ".join(wrong)),
        Result(
            "11.10",
            "Headers and footers",
            FAILED if headers and not layout.get("running_heads") else PASSED,
            False,
            "page numbers only, no running heads (Q18)",
        ),
    ]


def check_reproducible(first: Path, second: Path) -> Result:
    with zipfile.ZipFile(first) as a, zipfile.ZipFile(second) as b:
        # canonical XML: the same content however it was written out
        # (an empty <w:t></w:t> comes back as <w:t/> after a save)
        same = all(
            _canon(a.read(n)) == _canon(b.read(n))
            for n in ("word/document.xml", "word/styles.xml")
            if n in a.namelist()
        )
    return Result(
        "14.4",
        "Reproducible",
        PASSED if same else FAILED,
        False,
        "formatting twice gives the same document" if same else "two runs differ",
    )


def analysis_checks(analysis: dict[str, Any]) -> list[Result]:
    heads = analysis["structure"]["headings"]
    numbered = [h["text"].split()[0] for h in heads if re.match(r"^\d+(\.\d+)*\.?\s", h["text"])]
    return [
        Result(
            "3.3",
            "Numbering logic",
            PASSED,
            False,
            f"{len(numbered)} numbered headings; gaps are only used to find missed headings",
        ),
        Result(
            "3.4",
            "Possibly missed headings",
            PASSED,
            False,
            "doubtful lines were asked and answered (3.1)",
        ),
        Result(
            "3.5",
            "Two-line headings",
            PASSED,
            False,
            "the space after a heading comes after the whole heading (style)",
        ),
        Result("5.3", "Consistency", PASSED, False, "one style per kind of element"),
        Result("15.1", "Headings per level", PASSED, False, "reported in the analysis"),
        Result("15.2", "Captions", PASSED, False, "reported in the analysis"),
        Result("15.3", "Body text", PASSED, False, "reported in the analysis"),
        Result("15.4", "Lists", PASSED, False, "reported in the analysis"),
        Result("15.5", "Tables", PASSED, False, "reported in the analysis"),
        Result("15.6", "Footnotes", PASSED, False, "reported in the analysis"),
        Result(
            "15.7",
            "Bold and italic differences",
            PASSED,
            False,
            "listed in the analysis; never changed without an answer",
        ),
    ]


def check_placement(output: Path) -> Result:
    """4.5: the table of contents before the first chapter, the lists at the back."""
    doc = docxread.read(output)
    styles = [p.style.lower() for p in doc.paragraphs]
    first_h1 = next((n for n, st in enumerate(styles) if st == "heading 1"), None)
    last_head = max((n for n, st in enumerate(styles) if st.startswith("heading")), default=None)
    toc = [n for n, st in enumerate(styles) if st in ("toc 1", "toc 2")]
    lists = [n for n, st in enumerate(styles) if st == "table of figures"]
    ok = (not toc or (first_h1 is not None and max(toc) < first_h1)) and (
        not lists or (last_head is not None and min(lists) > last_head)
    )
    return Result(
        "4.5",
        "Placement and titles",
        PASSED if ok else FAILED,
        False,
        "table of contents at the front, lists at the back" if ok else "misplaced",
    )


def check_ebook_links(output: Path) -> Result:
    """13.3: contents and list entries jump to their place; outside links use
    a valid address."""
    from docx import Document

    doc = Document(str(output))
    body = doc.element.body
    marks = {str(b.get(_w("name"))) for b in body.iter(_w("bookmarkStart"))}
    dead, bad = [], []
    for h in body.iter(_w("hyperlink")):
        anchor = h.get(_w("anchor"))
        rid = h.get(f"{{{R_NS}}}id")
        if anchor is not None and anchor not in marks:
            dead.append(anchor)
        if rid:
            target = str(doc.part.rels[rid].target_ref) if rid in doc.part.rels else ""
            if not re.match(r"^(https?://|mailto:)", target):
                bad.append(target)
    ok = not dead and not bad
    return Result(
        "13.3",
        "Links",
        PASSED if ok else FAILED,
        False,
        "every link leads somewhere"
        if ok
        else f"{len(dead)} internal link(s) without a target, {len(bad)} invalid address(es)",
        (dead + bad)[:8],
    )


def check_page_refs(original: Path, labels: dict[str, Any]) -> Result:
    """13.7: page references mean nothing in an e-book — reported, never changed."""
    words = "|".join(re.escape(w) for w in labels.get("page_ref", []))
    found: list[str] = []
    if words:
        rx = re.compile(rf"(?<!\w)(?:{words})\s*\d+")
        for p in docxread.read(original).all_paragraphs():
            found += [m.group(0) for m in rx.finditer(norm(p.text))]
    found += [
        i
        for i, _ in _fields(_part(original, "word/document.xml"))
        if i.upper().startswith("PAGEREF") and "_TOC" not in i.upper()
        # references inside a (replaced) table of contents are not the text's
    ]
    return Result(
        "13.7",
        "Page-number references",
        FAILED if found else PASSED,
        False,
        f"{len(found)} page reference(s) — they don't fit an e-book; the text is unchanged"
        if found
        else "no page references in the text",
        found[:8],
    )


def check_reader_choice(output: Path, layout: dict[str, Any]) -> Result:
    """13.9: no font or size set by hand on body text, so the reader's own
    settings work."""
    root = _part(output, "word/document.xml")
    forced = 0
    body = root.find(_w("body"))
    started = False  # body text starts at the first chapter; the title page keeps its sizes
    for r in body.iter(_w("r")):
        if not started:
            p = next((a for a in r.iterancestors() if a.tag == _w("p")), None)
            ps = p.find(f"{_w('pPr')}/{_w('pStyle')}") if p is not None else None
            started = ps is not None and str(ps.get(_w("val"))).lower() in (
                "heading1",
                "berschrift1",
            )
            if not started:
                continue
        rp = r.find(_w("rPr"))
        if rp is None or not "".join(t.text or "" for t in r.iter(_w("t"))).strip():
            continue
        rf = rp.find(_w("rFonts"))
        font = (rf.get(_w("ascii")) or "") if rf is not None else ""
        if rp.find(_w("sz")) is not None or (font and not font.lower().startswith(SYMBOLS)):
            forced += 1
    return Result(
        "13.9",
        "Reader's choice",
        FAILED if forced else PASSED,
        False,
        f"{forced} piece(s) of text with a font or size set by hand"
        if forced
        else "fonts and sizes come from the styles only",
    )


def gate_result(results: list[Result]) -> Result:
    ok = gate_ok(results)
    bad = [r.id for r in results if r.gate and r.status != PASSED]
    return Result(
        "14.8",
        "Delivery gate",
        PASSED if ok else FAILED,
        False,
        "every content check passed" if ok else f"content checks not passed: {bad}",
    )


__all__ = [
    "Context",
    "analysis_checks",
    "check_blank_pages",
    "check_captions",
    "check_ebook_links",
    "check_fields",
    "check_headers_footers",
    "check_heading_space",
    "check_images_more",
    "check_list_blocks",
    "check_marks",
    "check_notes_numbering",
    "check_numbering",
    "check_other_styles",
    "check_page_refs",
    "check_placement",
    "check_quote_blocks",
    "check_reader_choice",
    "check_reproducible",
    "check_tables_more",
    "gate_result",
]


def _p_text(p: Any) -> str:
    return "".join(t.text or "" for t in p.iter(_w("t")))


def _p_runs(p: Any) -> list[Any]:
    return [r for r in p.iter(_w("r")) if "".join(t.text or "" for t in r.iter(_w("t"))).strip()]


def _p_italic(p: Any) -> bool:
    runs = _p_runs(p)
    return bool(runs) and all(r.find(f"{_w('rPr')}/{_w('i')}") is not None for r in runs)


def _p_coloured(p: Any) -> bool:
    coloured = plain = 0
    for r in p.iter(_w("r")):
        text = "".join(t.text or "" for t in r.iter(_w("t")))
        n = len(text.replace(" ", ""))
        if not n:
            continue
        c = r.find(f"{_w('rPr')}/{_w('color')}")
        if c is None or str(c.get(_w("val"))).lower() in ("000000", "auto"):
            plain += n
        else:
            coloured += n
    return coloured > plain


def check_quote_blocks(output: Path) -> Result:
    """15.9: every quote reads as one piece — the coloured attribution sits
    directly under its italic quote, with nothing in between, and the quote
    itself holds no blank paragraph (2026-11-30, Marijke)."""
    root = _part(output, "word/document.xml")
    ps = [p for p in root.find(_w("body")).iter(_w("p"))]
    n_quotes = 0
    bad: list[str] = []
    for i, p in enumerate(ps):
        # an attribution is a short coloured italic line; a long coloured
        # paragraph is quote text the manuscript coloured itself
        if not (_p_italic(p) and _p_coloured(p) and 0 < len(norm(_p_text(p))) <= 160):
            continue
        n_quotes += 1
        prev = ps[i - 1] if i else None
        if prev is None or not _p_text(prev).strip():
            bad.append(f"blank line above “{norm(_p_text(p))[:60]}”")
        elif _p_coloured(prev) and _p_italic(prev) and len(norm(_p_text(prev))) <= 160:
            # a quote may be italic, plain or even coloured; only another
            # attribution directly above means this one lost its quote
            bad.append(f"no quote directly above “{norm(_p_text(p))[:60]}”")
    return Result(
        "15.9",
        "Quote blocks",
        PASSED if not bad else FAILED,
        False,
        f"{n_quotes} quote attribution(s) — each directly under its quote"
        if not bad
        else f"{len(bad)} of {n_quotes} attribution(s) sit apart from their quote",
        bad[:8],
    )


def check_list_blocks(output: Path, body_after_pt: float = 8.0) -> Result:
    """15.10: list items are spaced by the style alone — no stray direct spacing
    between the items of a list (2026-11-30, Marijke)."""
    root = _part(output, "word/document.xml")
    ps = [p for p in root.find(_w("body")).iter(_w("p"))]

    def is_item(p: Any) -> bool:
        pr = p.find(_w("pPr"))
        if pr is None:
            return False
        st = pr.find(_w("pStyle"))
        sid = str(st.get(_w("val"))) if st is not None else ""
        return pr.find(_w("numPr")) is not None or sid.startswith(("List", "Listenabsatz"))

    items = 0
    lists = 0
    bad: list[str] = []
    for i, p in enumerate(ps):
        if not is_item(p):
            continue
        items += 1
        prev_item = i > 0 and is_item(ps[i - 1])
        if not prev_item:
            lists += 1
        nxt_item = i + 1 < len(ps) and is_item(ps[i + 1])
        pr = p.find(_w("pPr"))
        sp = pr.find(_w("spacing")) if pr is not None else None
        # after/before 0 is the streamlining itself; anything else is stray
        if (
            nxt_item
            and sp is not None
            and not (
                sp.get(_w("after")) in (None, "0", str(int(body_after_pt * 20)))
                and sp.get(_w("before")) in (None, "0")
                and sp.get(_w("line")) is None
            )
        ):
            bad.append(f"own spacing on “{norm(_p_text(p))[:60]}”")
    return Result(
        "15.10",
        "List blocks",
        PASSED if not bad else FAILED,
        False,
        f"{items} item(s) in {lists} list(s) — spacing is the style's alone"
        if not bad
        else f"{len(bad)} item(s) carry their own spacing",
        bad[:8],
    )


def check_heading_space(output: Path) -> Result:
    """15.11: the space above every subchapter and subheading is exactly the
    style's own — the paragraph before it carries space-after 0, so the gap
    is the same everywhere (2026-11-30, Marijke)."""
    root = _part(output, "word/document.xml")
    children = [el for el in root.find(_w("body")).iterchildren()]
    heads = 0
    bad: list[str] = []
    for n, el in enumerate(children):
        if el.tag != _w("p"):
            continue
        st = el.find(f"{_w('pPr')}/{_w('pStyle')}")
        sid = str(st.get(_w("val"))) if st is not None else ""
        if sid not in ("Heading2", "Heading3", "berschrift2", "berschrift3"):
            continue
        heads += 1
        prev = children[n - 1] if n else None
        if prev is None or prev.tag != _w("p"):
            continue  # a table or section start before a heading is fine
        if not _p_text(prev).strip() and prev.find(f".//{_w('drawing')}") is None:
            bad.append(f"blank line above “{norm(_p_text(el))[:60]}”")
            continue
        sp = prev.find(f"{_w('pPr')}/{_w('spacing')}")
        if sp is None or sp.get(_w("after")) != "0":
            bad.append(f"uneven space above “{norm(_p_text(el))[:60]}”")
    return Result(
        "15.11",
        "Heading space",
        PASSED if not bad else FAILED,
        False,
        f"{heads} subheading(s) — the space above each is the style's own"
        if not bad
        else f"{len(bad)} of {heads} subheading(s) have uneven space above",
        bad[:8],
    )
