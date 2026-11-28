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
LABEL = re.compile(r"^(\d{1,3}|[a-zA-Z]|[ivxlcdmIVXLCDM]{1,4})$")
STAND_INS = ("opensymbol", "freeserif", "liberationserif", "dejavu", "symbol")


def _tokens(text: str) -> list[str]:
    """Words and numbers, hyphens ignored: a hyphen at a line end and a
    hyphenated compound read the same on both sides."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(rf"[{HYPHENS}]\s*\n\s*", "", text)  # hyphen at a line end
    text = re.sub(rf"[{HYPHENS}]", "", text)
    return re.findall(r"[^\W_]+", text)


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


def docx_tokens(docx: Path) -> tuple[list[str], set[int]]:
    """The book file's visible words in reading order (generated contents
    included) and where list items start (their labels are drawn, not typed)."""
    with zipfile.ZipFile(docx) as z:
        root = etree.fromstring(z.read("word/document.xml"))
        styles = etree.fromstring(z.read("word/styles.xml"))
    numbered_styles = {
        str(s.get(_w("styleId")))
        for s in styles.iter(_w("style"))
        if s.find(f"{_w('pPr')}/{_w('numPr')}") is not None
    }
    tokens: list[str] = []
    starts: set[int] = set()
    for p in root.iter(_w("p")):
        ppr = p.find(_w("pPr"))
        num = ppr.find(_w("numPr")) if ppr is not None else None
        ps = ppr.find(_w("pStyle")) if ppr is not None else None
        nid = num.find(_w("numId")) if num is not None else None
        listed = (num is not None and (nid is None or nid.get(_w("val")) != "0")) or (
            num is None and ps is not None and ps.get(_w("val")) in numbered_styles
        )
        parts: list[str] = []
        for r in p.iter(_w("r")):
            # only this paragraph's own runs (a text box has its own paragraphs);
            # deleted text is not shown
            holder = next(x for x in r.iterancestors() if x.tag in (_w("del"), _w("p")))
            if holder is not p:
                continue
            rp = r.find(_w("rPr"))
            if rp is not None and rp.find(_w("vanish")) is not None:
                continue
            for c in r:
                if c.tag == _w("t"):
                    parts.append(c.text or "")
                elif c.tag in (_w("tab"), _w("br"), _w("cr")):
                    parts.append(" ")
        found = _tokens("".join(parts))
        if listed and found:
            starts.add(len(tokens))
        tokens += found
    return tokens, starts


def pdf_tokens(pdf: Path) -> list[str]:
    """The PDF's words in reading order, page numbers left out."""
    from pypdf import PdfReader

    texts = []
    for n, page in enumerate(PdfReader(str(pdf)).pages):
        text = (page.extract_text() or "").rstrip()
        # the page number in the footer comes last; a word hyphenated across
        # the page break then joins up with the next page
        texts.append(re.sub(rf"\s*(?<!\d){n + 1}$", "", text))
    return _tokens("\n".join(texts))


def compare(
    a: list[str], starts: set[int], b: list[str], headers: list[list[str]] | None = None
) -> list[str]:
    """Differences between the book file's words `a` and the PDF's `b`. Expected
    in the PDF only: a list label (1, a, iv) where a list item starts, and a
    table's header row repeated on the next page."""
    issues: list[str] = []
    i = j = 0
    while i < len(a) and j < len(b) and len(issues) < 20:
        if a[i] == b[j]:
            i += 1
            j += 1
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
            f"after “{' '.join(a[max(0, i - 6) : i])}”: book file “{' '.join(a[i : i + 6])}” — "
            f"PDF “{' '.join(b[j : j + 6])}”"
        )
        i, j = _resync(a, b, i, j)
    if not issues:
        if i < len(a):
            issues.append(f"missing at the end of the PDF: “{' '.join(a[i : i + 8])}”")
        if j < len(b):
            issues.append(f"extra at the end of the PDF: “{' '.join(b[j : j + 8])}”")
    return issues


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
    a, starts = docx_tokens(docx)
    b = pdf_tokens(pdf)
    issues = compare(a, starts, b, header_rows(docx))
    results.append(
        Result(
            "1.1",
            "Word sequence",
            FAILED if issues else PASSED,
            True,
            f"{len(a)} words and numbers in the book file; the PDF says exactly the same"
            " (page numbers, list labels and repeated table headers aside; hyphens ignored)"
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
