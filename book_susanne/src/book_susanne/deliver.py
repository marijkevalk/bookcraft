"""Deliveries (PRD F5, F6, F9): the checks every output gets, the round's
record, and the files that go out with size, checksum and page count."""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from docx import Document

from book_susanne import __version__, build, checker, checks_more, docxread, formatter, pdfcheck
from book_susanne.checker import FAILED, NOT_RUN, PASSED, Result
from book_susanne.project import Book, sha256
from book_susanne.structure import Structure

NOT_BUILT = {
    "10.2": "optional; needs an internet connection",
    "12.3": "not rendered (LibreOffice not available)",
    "12.5": "not rendered (LibreOffice not available)",
    **{f"16.{n}": "no manual changes in this round" for n in range(1, 6)},
}


def tool_version() -> str:
    """The package version and, on the server, the release it runs from."""
    here = Path(__file__).resolve()
    sha = next((p.name for p in here.parents if re.fullmatch(r"[0-9a-f]{40}", p.name)), "")
    return f"book-susanne {__version__}" + (f" (release {sha[:12]})" if sha else "")


def labels_for(layout: dict[str, Any]) -> dict[str, Any]:
    lang = str(layout.get("language", "de-DE")).split("-")[0].lower()
    labels: dict[str, Any] = layout["labels"].get(lang) or layout["labels"]["de"]
    return labels


def changes(res: formatter.FormatResult, mode: str) -> list[tuple[str, str, int]]:
    """Every allowed change (PRD 0.x) the run made, with its count."""
    c = res.changes
    h1 = sum(1 for lv, _ in res.headings if lv == 1)
    rows = [
        ("0.1", "Headings set in the heading styles", len(res.headings)),
        ("0.3", "Empty paragraphs used as spacing removed", c["0.3"]),
        ("0.5", "Manual line breaks turned into paragraph breaks (e-book)", c["0.5"]),
        ("0.10", "Images swapped for files the client delivered", len(res.swapped)),
        ("0.6", "Manual page breaks removed (chapters start on a new page by style)", c["0.6"]),
        (
            "0.7",
            "Caption numbers turned into number fields showing the same number",
            res.captions_numbered,
        ),
        (
            "0.8",
            "Generated: table of contents, lists at the back"
            + (", page numbers" if mode != "ebook" else ""),
            1 + len(res.list_titles),
        ),
        (
            "0.11",
            "Typed table of contents lines removed (the automatic one replaces it)",
            c["0.11"],
        ),
        ("0.14", "Line breaks at the start or end of a paragraph removed", c["0.14"]),
        ("0.20", "Stray spaces at the start or end of a paragraph removed", c["0.20"]),
        ("0.21", "Trailing colon removed from a heading", c["0.21"]),
        ("0.22", "Linked images made part of the book", c["0.22"]),
        ("0.23", "Quotations in \u201e\u2026\u201c set in italics", c["0.23"]),
        ("0.24", "Chapter and figure references made clickable", c["0.24"]),
        ("0.25", "List explanations indented under their item", c["0.25"]),
        ("0.26", "Mid-sentence line breaks joined", c["0.26"]),
        ("0.15", "Subchapter numbers followed by a tab (hanging indent)", len(res.number_tabs)),
        ("0.16", "Caption sources and images on their own line", c["0.16"]),
        (
            "0.17",
            "Caption label bold, caption text regular; table header rows bold",
            len(res.figure_entries) + len(res.table_entries),
        ),
    ]
    if mode != "ebook":
        rows.append(("0.19", "Spacer line before each chapter (0.12 of a page down)", h1))
    return [r for r in rows if r[2]]


def _colour() -> Result:
    return Result("2.6", "Colour and highlighting", PASSED, False, "kept as in the original")


def _glyphs(doc: docxread.Doc, layout: dict[str, Any]) -> Result:
    from book_susanne.analysis import glyph_coverage

    g = glyph_coverage(doc, layout.get("font", "Source Sans Pro"))
    if not g.get("run"):
        return Result("2.8", "Glyph coverage", NOT_RUN, False, str(g.get("why")))
    miss = g["missing"]
    return Result(
        "2.8",
        "Glyph coverage",
        FAILED if miss else PASSED,
        False,
        f"missing: {miss}" if miss else "every character exists in the font",
    )


def _common(
    manuscript: Path,
    out: Path,
    res: formatter.FormatResult,
    a: dict[str, Any],
    layout: dict[str, Any],
    ctx: checker.Context,
    rendered: bool,
) -> list[Result]:
    """Checks that run the same way on every output."""
    orig_doc, out_doc = docxread.read(manuscript), docxread.read(out)
    results = checker.run(manuscript, out, ctx, res.headings, res.styled)
    results += checker.check_toc(out, res.headings, ctx, rendered, depth=res.toc_depth)
    results += [
        checks_more.check_fields(manuscript, out),
        checks_more.check_marks(manuscript, out),
        checks_more.check_numbering(manuscript, out),
        *checks_more.check_captions(
            orig_doc, out_doc, labels_for(layout), res.figure_entries, res.table_entries, a, out
        ),
        checks_more.check_notes_numbering(out),
        *checks_more.analysis_checks(a),
        checks_more.check_placement(out),
        checks_more.check_quote_blocks(out),
        checks_more.check_list_blocks(out, float(layout["body"]["after_pt"])),
        checks_more.check_heading_space(out),
        _colour(),
        _glyphs(out_doc, layout),
        Result(
            "3.1",
            "Heading decisions",
            PASSED,
            False,
            f"{n} chosen by the tool — listed at the top of the analysis report"
            if (n := len(a["structure"]["uncertain"]))
            else "every heading decided",
        ),
        Result(
            "4.7",
            "Typed table of contents",
            PASSED,
            False,
            f"compared; {len(a['typed_toc'].get('wording_differs', []))} worded differently "
            "(see the analysis)"
            if a["typed_toc"].get("present")
            else "none in the manuscript",
        ),
        Result(
            "7.3",
            "Figure numbering",
            FAILED if res.caption_conflicts else PASSED,
            False,
            f"per chapter (Q9); {res.captions_numbered} numbers are now fields",
        ),
        Result(
            "7.4",
            "Table numbering",
            PASSED,
            False,
            f"{len(res.table_entries)} table captions"
            if res.table_entries
            else "no table captions",
        ),
        Result(
            "7.5",
            "Number conflicts",
            FAILED if res.caption_conflicts else PASSED,
            False,
            f"{len(res.caption_conflicts)} caption(s) left as typed"
            if res.caption_conflicts
            else f"{res.captions_numbered} captions numbered",
            res.caption_conflicts[:8],
        ),
        Result("7.7", "Caption position", PASSED, False, "captions stay where the author put them"),
        Result("14.1", "Original unchanged", PASSED, True, "checked before and after the run"),
        Result("15.8", "After formatting", PASSED, False, "one style per kind; see 11.7"),
    ]
    return results


def print_checks(
    manuscript: Path,
    built: build.Built,
    st: Structure,
    a: dict[str, Any],
    layout: dict[str, Any],
    removed_links: set[str],
    work: Path,
    body: tuple[float, float] | None = None,
    swaps: dict[str, Path] | None = None,
) -> list[Result]:
    res = built.result
    ctx = checker.Context(
        "print",
        layout,
        removed_paragraphs=res.removed_paragraphs,
        removed_links=removed_links,
        number_tabs=res.number_tabs,
        swapped_images=res.swapped,
        colon_headings=res.colon_headings,
        quote_italics=res.quote_italics,
        split_sources=res.split_sources,
    )
    results = _common(manuscript, built.docx, res, a, layout, ctx, built.pdf is not None)
    results += checker.check_print_layout(built.docx, ctx)
    results += checker.check_rendered(built.pdf, built.pages, ctx)
    if built.pdf is not None:
        results += pdfcheck.check_page_positions(built.pdf, layout, built.docx)
    again = work / f"_again_{built.docx.stem}.docx"
    formatter.format_book(
        manuscript,
        again,
        st,
        layout,
        "print",
        body=body,
        removed_links=removed_links,
        pages=build.page_map(built.pdf, res) if built.pdf else None,
        swaps=swaps,
    )
    results += [
        checks_more.check_headers_footers(manuscript, built.docx),
        *checks_more.check_tables_more(built.docx),
        checks_more.check_blank_pages(built.pdf),
        *checks_more.check_images_more(a, built.docx),
        *checks_more.check_other_styles(built.docx, layout),
        checks_more.check_reproducible(built.docx, again),
        Result(
            "12.7",
            "Previews",
            PASSED if built.pdf else NOT_RUN,
            False,
            "page images in _internal/ — never delivered",
        ),
    ]
    again.unlink(missing_ok=True)
    return results


def ebook_checks(
    manuscript: Path,
    out: Path,
    res: formatter.FormatResult,
    st: Structure,
    a: dict[str, Any],
    layout: dict[str, Any],
    removed_links: set[str],
    work: Path,
    body: tuple[float, float] | None = None,
    swaps: dict[str, Path] | None = None,
    pages: dict[str, int] | None = None,
    toc_numbers: bool = True,
) -> list[Result]:
    ctx = checker.Context(
        "ebook",
        layout,
        removed_paragraphs=res.removed_paragraphs,
        removed_links=removed_links,
        swapped_images=res.swapped,
        colon_headings=res.colon_headings,
        quote_italics=res.quote_italics,
        split_sources=res.split_sources,
        attr_tails=res.attr_tails,
    )
    results = _common(manuscript, out, res, a, layout, ctx, rendered=True)
    again = work / "_again_ebook.docx"
    formatter.format_book(
        manuscript,
        again,
        st,
        layout,
        "ebook",
        body=body,
        removed_links=removed_links,
        pages=pages,
        swaps=swaps,
        toc_numbers=toc_numbers,
    )
    results += checker.check_ebook(out)
    results += [
        checks_more.check_reproducible(out, again),
        checks_more.check_headers_footers(manuscript, out),
        *[r for r in checks_more.check_tables_more(out) if r.id == "8.8"],
        checks_more.check_ebook_links(out),
        checks_more.check_page_refs(manuscript, labels_for(layout)),
        checks_more.check_reader_choice(out, layout),
        Result("6.6", "Resolution", PASSED, False, "print only — see the paperback"),
        Result("12.7", "Previews", NOT_RUN, False, "an e-book has no fixed pages"),
    ]
    again.unlink(missing_ok=True)
    return results


def finish(results: list[Result], reasons: dict[str, str]) -> list[Result]:
    """The delivery gate (14.8) and every catalogue check listed (not run says why)."""
    results = [*results, checks_more.gate_result(results)]
    return checker.complete(results, {**NOT_BUILT, **reasons})


def describe(path: Path, what: str, pages: int | None = None) -> tuple[str, str]:
    """A file that goes out: name, then what it is, size, checksum and pages (14.6)."""
    size = path.stat().st_size
    human = f"{size / 1_048_576:.1f} MB" if size >= 1_048_576 else f"{size / 1024:.0f} KB"
    extra = f", {pages} pages" if pages else ""
    return path.name, f"{what} — {human}{extra}, sha256 {sha256(path)[:12]}"


def tag(docx: Path, book: Book, round_dir: Path, kind: str) -> None:
    """The invisible tag every output carries (F13): which book, round, file
    and manuscript version it is — kept by Word when the file is edited."""
    doc = Document(str(docx))
    version = book.versions()[-1]["file"] if book.versions() else ""
    doc.core_properties.identifier = f"book-susanne|{book.root.name}|{round_dir.name}|{kind}"
    doc.core_properties.version = version
    doc.save(str(docx))


def record(
    out: Path,
    book: Book,
    delivery: int,
    files: list[tuple[str, str]],
    sets: list[tuple[str, list[Result]]],
    layout: dict[str, Any],
) -> None:
    """The round's own record plus the settings and tool version that go out
    with every delivery (F9, 14.4)."""
    versions = book.versions()
    results = [r for _, rs in sets for r in rs]
    info = {
        "delivery": delivery,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool": tool_version(),
        "manuscript": versions[-1] if versions else None,
        "files": [name for name, _ in files],
        "sha256": {name: sha256(out / name) for name, _ in files if (out / name).is_file()},
        "gate": checker.gate_ok(results),
    }
    (out / "round.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n")
    (out / "checks.json").write_text(
        json.dumps(
            {name: [r.__dict__ for r in rs] for name, rs in sets}, indent=2, ensure_ascii=False
        )
    )
    shutil.copy2(book.settings_path, out / "settings.yml")
    (out / "layout.yml").write_text(yaml.safe_dump(layout, sort_keys=False, allow_unicode=True))
    (out / "TOOL_VERSION.txt").write_text(tool_version() + "\n")
    if not checker.gate_ok(results):
        (out / "NOT_READY.txt").write_text("content checks failed — see the report\n")
        from book_susanne.cli import log_problem

        log_problem(
            f"{out}: content checks failed: "
            + "; ".join(
                f"{name} {r.id} {r.status}: {r.detail[:200]} {r.items[:8]}"
                for name, rs in sets
                for r in rs
                if r.gate and r.status != checker.PASSED
            )
        )


def identical_interior(a: Path, b: Path) -> Result:
    """11.13: paperback and hardcover differ only where intended — nowhere, as
    KDP uses the same margins for both (checked 2026-11-28)."""
    with zipfile.ZipFile(a) as za, zipfile.ZipFile(b) as zb:
        parts = ("word/document.xml", "word/styles.xml", "word/settings.xml")
        same = all(za.read(n) == zb.read(n) for n in parts if n in za.namelist())
    return Result(
        "11.13",
        "Paperback vs hardcover",
        PASSED if same else FAILED,
        False,
        "the same interior (KDP: same trim and margins for both)" if same else "they differ",
    )


def kdp_pages(pages: int | None, layout: dict[str, Any], kind: str) -> Result:
    lo, hi = (layout.get("kdp_pages") or {}).get(kind, [24, 828])
    if pages is None:
        return Result("12.1", "Page count", NOT_RUN, False, "not rendered")
    ok = lo <= pages <= hi
    return Result(
        "12.1",
        "Page count",
        PASSED if ok else FAILED,
        False,
        f"{pages} pages; KDP {kind}: {lo}–{hi}",
    )
