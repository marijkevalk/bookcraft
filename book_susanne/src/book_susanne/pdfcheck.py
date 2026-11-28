"""Checks on the print PDFs (PRD F11): the PDF says exactly what the approved
DOCX says, and the pages are what KDP prints."""

from __future__ import annotations

import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

from lxml import etree

from book_susanne import render
from book_susanne.checker import FAILED, PASSED, Result, _w
from book_susanne.checks_more import check_blank_pages
from book_susanne.structure import norm

HYPHENS = "-‐‑­"
NOTE = "\x00note:"  # a footnote mark in the book file's words
M_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"]
LABEL = re.compile(r"^(\d{1,3}|[a-zA-Z]|[ivxlcdmIVXLCDM]{1,4})$")
STAND_INS = ("opensymbol", "freeserif", "liberationserif", "dejavu", "symbol")


def _tokens(text: str) -> list[str]:
    """Words and numbers, hyphens ignored: a hyphen at a line end and a
    hyphenated compound read the same on both sides."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(rf"[{HYPHENS}]\s*\n\s*", "", text)  # hyphen at a line end
    text = re.sub(rf"[{HYPHENS}]", "", text)
    # letters and digits apart: a note mark glued to its word ("Fußnote1") still lines up
    return re.findall(r"[^\W\d_]+|\d+", text)


def header_rows(docx: Path) -> list[list[str]]:
    """The words of every table header row that repeats on each page (8.4)."""
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    rows = []
    for tr in root.iter(_w("tr")):
        if tr.find(f"{_w('trPr')}/{_w('tblHeader')}") is not None:
            words = _tokens(" ".join(t.text or "" for t in tr.iter(_w("t"))))
            if words:
                rows.append(words)
    return rows


def _note_texts(z: zipfile.ZipFile, part: str, tag: str) -> dict[str, list[str]]:
    if part not in z.namelist():
        return {}
    root = etree.fromstring(z.read(part))
    return {
        str(n.get(_w("id"))): _tokens(" ".join(t.text or "" for t in n.iter(_w("t"))))
        for n in root.iter(_w(tag))
    }


def docx_tokens(docx: Path) -> tuple[list[str], set[int], list[list[str]]]:
    """The book file's visible words in reading order (generated contents
    included), where list items start (their labels are drawn, not typed), and
    the blocks the PDF puts elsewhere on the page: each footnote (its number,
    then its text) and each text box."""
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        styles = etree.fromstring(z.read("word/styles.xml"))
        footnotes = _note_texts(z, "word/footnotes.xml", "footnote")
        endnotes = _note_texts(z, "word/endnotes.xml", "endnote")
    numbered_styles = {
        str(s.get(_w("styleId")))
        for s in styles.iter(_w("style"))
        if s.find(f"{_w('pPr')}/{_w('numPr')}") is not None
    }
    tokens: list[str] = []
    starts: set[int] = set()
    floating: list[list[str]] = []
    boxes: dict[int, list[str]] = {}
    marks = {"fn": 0, "en": 0}
    for p in root.iter(_w("p")):
        ancestors = list(p.iterancestors())
        if any(x.tag == f"{MC}Fallback" for x in ancestors):
            continue  # the same text box again, for older readers
        box = next((x for x in ancestors if x.tag == _w("txbxContent")), None)
        ppr = p.find(_w("pPr"))
        num = ppr.find(_w("numPr")) if ppr is not None else None
        ps = ppr.find(_w("pStyle")) if ppr is not None else None
        nid = num.find(_w("numId")) if num is not None else None
        listed = (num is not None and (nid is None or nid.get(_w("val")) != "0")) or (
            num is None and ps is not None and ps.get(_w("val")) in numbered_styles
        )
        found: list[str] = []
        parts: list[str] = []
        for r in p.iter(_w("r"), f"{M_NS}r"):
            # only this paragraph's own runs (a text box has its own paragraphs);
            # deleted text is not shown
            holder = next(x for x in r.iterancestors() if x.tag in (_w("del"), _w("p")))
            if holder is not p:
                continue
            rp = r.find(_w("rPr"))
            if rp is not None and rp.find(_w("vanish")) is not None:
                continue
            for c in r:
                if c.tag in (_w("t"), f"{M_NS}t"):  # text, and an equation's text
                    parts.append(c.text or "")
                elif c.tag in (_w("tab"), _w("br"), _w("cr")):
                    parts.append(" ")
                elif c.tag in (_w("footnoteReference"), _w("endnoteReference")):
                    kind = "fn" if c.tag == _w("footnoteReference") else "en"
                    marks[kind] += 1
                    n = marks[kind]
                    label = str(n) if kind == "fn" else ROMAN[(n - 1) % len(ROMAN)]
                    found += [*_tokens("".join(parts)), NOTE + label]
                    parts = []
                    texts = footnotes if kind == "fn" else endnotes
                    floating.append([label, *texts.get(str(c.get(_w("id"))), [])])
        found += _tokens("".join(parts))
        if box is not None:
            boxes.setdefault(id(box), []).extend(found)
            continue
        if listed and found:
            starts.add(len(tokens))
        tokens += found
    floating += [b for b in boxes.values() if b]
    return tokens, starts, floating


def _without_page_number(text: str, number: int) -> str:
    """The page number in the footer comes at the end of a page's text — or just
    before a text box the PDF lists last. Its last appearance near the end goes;
    a word hyphenated across the page break then joins up with the next page."""
    tail = len(text) - 120
    hits = [m for m in re.finditer(rf"(?<![\d.,]){number}(?![\d.,])", text) if m.start() >= tail]
    if not hits:
        return text
    m = hits[-1]
    return (text[: m.start()].rstrip() + " " + text[m.end() :].lstrip()).strip()


def pdf_tokens(pdf: Path) -> list[str]:
    """The PDF's words in reading order, page numbers left out."""
    from pypdf import PdfReader

    texts = []
    for n, page in enumerate(PdfReader(str(pdf)).pages):
        texts.append(_without_page_number((page.extract_text() or "").rstrip(), n + 1))
    return _tokens("\n".join(texts))


def compare(
    a: list[str],
    starts: set[int],
    b: list[str],
    headers: list[list[str]] | None = None,
    floating: list[list[str]] | None = None,
) -> list[str]:
    """Differences between the book file's words `a` and the PDF's `b`. Expected
    in the PDF only: a list label (1, a, iv) where a list item starts, a table's
    header row repeated on the next page, and the floating blocks — footnotes
    at the bottom of the page, text boxes where they are drawn — each once."""
    issues: list[str] = []
    pending = [f for f in floating or [] if f]
    i = j = 0
    while i < len(a) and j < len(b) and len(issues) < 20:
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        block = next((f for f in pending if b[j : j + len(f)] == f), None)
        if block is not None:
            j += len(block)  # a footnote or text box, drawn here
            pending.remove(block)
            continue
        if a[i].startswith(NOTE):
            if b[j] == a[i][len(NOTE) :] or LABEL.match(b[j]):
                i += 1  # the note's mark in the text
                j += 1
                continue
            mark = a[i][len(NOTE) :]
            issues.append(f"footnote mark {mark} missing after “{' '.join(a[max(0, i - 6) : i])}”")
            i += 1
            continue
        if i in starts and LABEL.match(b[j]):
            j += 1  # the list's drawn number or letter
            continue
        repeated = next((h for h in headers or [] if b[j : j + len(h)] == h), None)
        if repeated:
            j += len(repeated)  # a header row repeated on the next page
            continue
        joined = _joined(a, b, i, j)
        if joined:
            i, j = joined  # a word the PDF reader split or joined: the same letters
            continue
        issues.append(
            f"after “{_show(a[max(0, i - 6) : i])}”: book file “{_show(a[i : i + 6])}” — "
            f"PDF “{' '.join(b[j : j + 6])}”"
        )
        i, j = _resync(a, b, i, j)
    while j < len(b) and (block := next((f for f in pending if b[j : j + len(f)] == f), None)):
        j += len(block)
        pending.remove(block)
    if not issues:
        if i < len(a):
            issues.append(f"missing at the end of the PDF: “{_show(a[i : i + 8])}”")
        if j < len(b):
            issues.append(f"extra at the end of the PDF: “{' '.join(b[j : j + 8])}”")
    issues += [f"not found in the PDF: “{' '.join(f[:8])}”" for f in pending]
    return issues


def _show(words: list[str]) -> str:
    return " ".join(f"[{w[len(NOTE) :]}]" if w.startswith(NOTE) else w for w in words)


def _joined(a: list[str], b: list[str], i: int, j: int) -> tuple[int, int] | None:
    """The same letters split differently: "Infor mationszwecken" in the PDF's
    text layer for "Informationszwecken" (or the other way round)."""
    for na in range(1, 4):
        for nb in range(1, 4):
            if (na, nb) != (1, 1) and "".join(a[i : i + na]) == "".join(b[j : j + nb]):
                return i + na, j + nb
    return None


def _resync(a: list[str], b: list[str], i: int, j: int, window: int = 300) -> tuple[int, int]:
    """The next place where both say the same five words."""
    for d in range(1, window):
        for di, dj in ((d, 0), (0, d), (d, d)):
            ii, jj = i + di, j + dj
            if a[ii : ii + 5] == b[jj : jj + 5] and len(a[ii : ii + 5]) == 5:
                return ii, jj
    return len(a), len(b)


def toc_numbers(docx: Path) -> list[tuple[str, int | None]]:
    """(title, page number) of every contents entry in the book file."""
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        styles = etree.fromstring(z.read("word/styles.xml"))
    toc_ids = {
        str(s.get(_w("styleId")))
        for s in styles.iter(_w("style"))
        if any(str(n.get(_w("val"))).lower() in ("toc 1", "toc 2") for n in s.iter(_w("name")))
    }
    out: list[tuple[str, int | None]] = []
    for p in root.iter(_w("p")):
        ps = p.find(f"{_w('pPr')}/{_w('pStyle')}")
        if ps is None or ps.get(_w("val")) not in toc_ids:
            continue
        text = "".join(
            (t.text or "") if t.tag == _w("t") else "\t" for t in p.iter(_w("t"), _w("tab"))
        )
        title, _, num = text.rpartition("\t")
        out.append((norm(title), int(num) if num.strip().isdigit() else None))
    return out


def check_pdf(
    docx: Path, pdf: Path, layout: dict[str, Any], kind: str, approved_sha: str | None
) -> list[Result]:
    from pypdf import PdfReader

    from book_susanne.deliver import kdp_pages
    from book_susanne.project import sha256

    results: list[Result] = []
    unchanged = approved_sha is None or sha256(docx) == approved_sha
    results.append(
        Result(
            "14.1",
            "Approved file unchanged",
            PASSED if unchanged else FAILED,
            True,
            "the PDF is made from exactly the approved book file"
            if unchanged
            else "the book file differs from the one approved",
        )
    )
    a, starts, floating = docx_tokens(docx)
    b = pdf_tokens(pdf)
    issues = compare(a, starts, b, header_rows(docx), floating)
    results.append(
        Result(
            "1.1",
            "Word sequence",
            FAILED if issues else PASSED,
            True,
            f"{len(a)} words and numbers in the book file; the PDF says exactly the same"
            " (page numbers, list labels and repeated table headers aside; footnotes and"
            " text boxes where they are drawn; hyphens ignored)"
            if not issues
            else f"{len(issues)} difference(s) between the book file and the PDF",
            issues[:8],
        )
    )
    reader = PdfReader(str(pdf))
    pages = len(reader.pages)
    want = tuple(round(c / 2.54 * 72, 2) for c in layout["page"]["trim_cm"])
    sizes = render.pdf_page_sizes(pdf)
    boxes_ok = all(
        [round(float(x), 2) for x in p.trimbox] == [round(float(x), 2) for x in p.mediabox]
        for p in reader.pages
    )
    results.append(
        Result(
            "11.1",
            "Page size",
            PASSED if sizes == {want} and boxes_ok else FAILED,
            False,
            f"every page {want[0]:g} × {want[1]:g} pt; no crop marks or bleed"
            if sizes == {want} and boxes_ok
            else f"page sizes {sorted(sizes)}, want {want}",
        )
    )
    results.append(kdp_pages(pages, layout, kind))
    inside = layout["page"]["margins_cm"]["inside"]
    need = next(
        (inch * 2.54 for lo, hi, inch in layout["kdp_inside_margin_in"] if lo <= pages <= hi), None
    )
    results.append(
        Result(
            "12.2",
            "KDP inside margin",
            PASSED if need is not None and inside >= need - 1e-9 else FAILED,
            False,
            f"minimum {need:.2f} cm for {pages} pages, the book uses {inside} cm"
            if need is not None
            else f"{pages} pages is outside KDP's table",
        )
    )
    results.append(check_blank_pages(pdf))
    results += check_page_positions(pdf, layout, docx)
    family = layout["font"].replace(" ", "").lower()
    not_embedded, others = [], []
    for page in reader.pages:
        for ref in ((page.get("/Resources") or {}).get("/Font") or {}).values():
            f = ref.get_object()
            name = str(f.get("/BaseFont", "")).split("+", 1)[-1].lstrip("/")
            desc = f.get("/FontDescriptor")
            if desc is None and f.get("/DescendantFonts"):
                desc = f["/DescendantFonts"][0].get_object().get("/FontDescriptor")
            d = desc.get_object() if desc is not None else {}
            if not any(k in d for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                not_embedded.append(name)
            if family not in name.lower() and not name.lower().startswith(STAND_INS):
                others.append(name)
    results.append(
        Result(
            "12.6",
            "Fonts",
            FAILED if not_embedded or others else PASSED,
            False,
            f"not embedded: {sorted(set(not_embedded))}; other fonts: {sorted(set(others))}"
            if not_embedded or others
            else f"every font embedded; text in {layout['font']}",
        )
    )
    outline = render.heading_pages(pdf)
    wrong = []
    k = 0
    for title, num in toc_numbers(docx):
        while k < len(outline) and norm(outline[k][0]) != title:
            k += 1
        if k >= len(outline):
            wrong.append(f"“{title[:50]}” not found in the PDF")
            break
        if num != outline[k][1]:
            wrong.append(f"“{title[:50]}”: contents say {num}, the PDF has it on {outline[k][1]}")
        k += 1
    results.append(
        Result(
            "4.4",
            "Up to date",
            FAILED if wrong else PASSED,
            False,
            "every contents page number matches the PDF" if not wrong else f"{len(wrong)} wrong",
            wrong[:8],
        )
    )
    results.append(
        Result(
            "14.2",
            "Valid file",
            FAILED if reader.is_encrypted else PASSED,
            False,
            "opens; no password; PDF " + str(reader.pdf_header).lstrip("%"),
        )
    )
    return results


# --- page positions (12.3, 12.5) ------------------------------------------------

LIVE_AREA_PT = 18.0  # KDP: everything at least 0.25 in from the trim edges (no bleed)

Matrix = tuple[float, float, float, float, float, float]


def _mul(a: Matrix, b: Matrix) -> Matrix:
    return (
        a[0] * b[0] + a[1] * b[2],
        a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2],
        a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4],
        a[4] * b[1] + a[5] * b[3] + b[5],
    )


def _matrix(values: Any) -> Matrix:
    v = [float(x) for x in values]
    return (v[0], v[1], v[2], v[3], v[4], v[5])


Box = tuple[float, float, float, float]


def _bbox(points: list[tuple[float, float]]) -> Box:
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def _clip(a: Box | None, b: Box) -> Box:
    if a is None:
        return b
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def _boxes(page: Any, reader: Any) -> tuple[list[Box], list[Any]]:
    """Visible image boxes (x0, y0, x1, y1 — clipping applied) and text pieces
    (text, x, y) on one page."""
    from pypdf.generic import ContentStream

    images: list[Box] = []

    def walk(stream: Any, resources: Any, ctm: Matrix, clip: Box | None, depth: int) -> None:
        xobjects = (resources or {}).get("/XObject") or {}
        stack: list[tuple[Matrix, Box | None]] = []
        cur, path, pending = ctm, [], False

        def at(x: float, y: float) -> tuple[float, float]:
            return (cur[0] * x + cur[2] * y + cur[4], cur[1] * x + cur[3] * y + cur[5])

        for operands, op in ContentStream(stream, reader).operations:
            if op == b"q":
                stack.append((cur, clip))
            elif op == b"Q" and stack:
                cur, clip = stack.pop()
            elif op == b"cm":
                cur = _mul(_matrix(operands), cur)
            elif op == b"re":
                x, y, w, h = (float(v) for v in operands)
                path += [at(x, y), at(x + w, y), at(x, y + h), at(x + w, y + h)]
            elif op in (b"m", b"l"):
                path.append(at(float(operands[0]), float(operands[1])))
            elif op in (b"c", b"v", b"y"):
                vals = [float(v) for v in operands]
                path += [at(vals[k], vals[k + 1]) for k in range(0, len(vals), 2)]
            elif op in (b"W", b"W*"):
                pending = True
            elif op in (b"n", b"f", b"F", b"f*", b"S", b"s", b"B", b"B*", b"b", b"b*"):
                if pending and path:
                    clip = _clip(clip, _bbox(path))
                path, pending = [], False
            elif op == b"Do" and operands[0] in xobjects:
                x = xobjects[operands[0]].get_object()
                if x.get("/Subtype") == "/Image":
                    box = _bbox([at(0, 0), at(1, 0), at(0, 1), at(1, 1)])
                    box = _clip(clip, box) if clip is not None else box
                    if box[2] > box[0] and box[3] > box[1]:
                        images.append(box)
                elif x.get("/Subtype") == "/Form" and depth < 3:
                    m = _matrix(x.get("/Matrix") or [1, 0, 0, 1, 0, 0])
                    walk(x, x.get("/Resources") or resources, _mul(m, cur), clip, depth + 1)

    walk(page.get_contents(), page.get("/Resources"), (1, 0, 0, 1, 0, 0), None, 0)
    texts: list[Any] = []

    def visit(text: str, cm: Any, tm: Any, _font: Any, _size: Any) -> None:
        if text.strip():
            m = _mul(_matrix(tm), _matrix(cm))
            texts.append((text.strip(), m[4], m[5]))

    page.extract_text(visitor_text=visit)
    return images, texts


def _widow_control(docx: Path) -> bool:
    """The body text style keeps lone first and last lines off a page."""
    with zipfile.ZipFile(docx) as z:
        styles = etree.fromstring(z.read("word/styles.xml"))
    for st in styles.iter(_w("style")):
        if st.get(_w("type")) == "paragraph" and st.get(_w("default")) in ("1", "true"):
            wc = st.find(f"{_w('pPr')}/{_w('widowControl')}")
            return wc is not None and wc.get(_w("val")) not in ("0", "false")
    return False


def check_page_positions(
    pdf: Path, layout: dict[str, Any], docx: Path | None = None
) -> list[Result]:
    """12.3: no heading at the bottom of a page; 12.5: nothing outside KDP's
    live area, no picture over text — read from the rendered pages."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf))
    bottom = layout["page"]["margins_cm"]["bottom"] / 2.54 * 72
    line = float(layout["body"]["line_pt"])
    stranded = []
    for title, page_no, top in _outline_tops(reader):
        if top is not None and top < bottom + 2.5 * line:
            stranded.append(f"“{norm(title)[:50]}” at the bottom of page {page_no}")
    outside, covered = [], []
    for n, page in enumerate(reader.pages, start=1):
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        images, texts = _boxes(page, reader)
        for x0, y0, x1, y1 in images:
            if (
                x0 < LIVE_AREA_PT - 0.5
                or y0 < LIVE_AREA_PT - 0.5
                or x1 > w - LIVE_AREA_PT + 0.5
                or y1 > h - LIVE_AREA_PT + 0.5
            ):
                outside.append(
                    f"page {n}: a picture reaches {min(x0, y0, w - x1, h - y1):.0f} pt "
                    "from the edge"
                )
        for text, x, y in texts:
            if not (
                LIVE_AREA_PT - 0.5 <= x <= w - LIVE_AREA_PT
                and LIVE_AREA_PT - 0.5 <= y <= h - LIVE_AREA_PT
            ):
                outside.append(f"page {n}: “{text[:30]}” outside the live area")
            if any(x0 + 1 < x < x1 - 1 and y0 + 1 < y < y1 - 1 for x0, y0, x1, y1 in images):
                covered.append(f"page {n}: “{text[:30]}” lies on a picture")
    widows = docx is not None and _widow_control(docx)
    if docx is not None and not widows:
        stranded.append("widow and orphan control is off in the body text style")
    return [
        Result(
            "12.3",
            "Page breaks",
            FAILED if stranded else PASSED,
            False,
            f"{len(stranded)} problem(s)"
            if stranded
            else "no heading at the bottom of a page"
            + ("; widow and orphan control on (no lone first or last lines)" if widows else ""),
            stranded[:8],
        ),
        Result(
            "12.5",
            "Nothing cut off or overlapping",
            FAILED if outside or covered else PASSED,
            False,
            f"{len(outside)} outside the live area, {len(covered)} text piece(s) on a picture"
            if outside or covered
            else f"all text and pictures at least {LIVE_AREA_PT / 72:.2f} in from the edges; "
            "no picture over text",
            (outside + covered)[:8],
        ),
    ]


def _outline_tops(reader: Any) -> list[tuple[str, int, float | None]]:
    out: list[tuple[str, int, float | None]] = []

    def walk(items: list[Any]) -> None:
        for it in items:
            if isinstance(it, list):
                walk(it)
                continue
            top = getattr(it, "top", None)
            out.append(
                (
                    str(getattr(it, "title", "")),
                    (reader.get_destination_page_number(it) or 0) + 1,
                    float(top) if top is not None else None,
                )
            )

    walk(list(reader.outline))
    return out
