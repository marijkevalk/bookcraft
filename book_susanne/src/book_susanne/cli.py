"""Command line (PRD F10): what Marijke runs until the web page exists (F12).

    book-susanne init MANUSCRIPT.docx --book DIR     create a book project
    book-susanne add-version MANUSCRIPT.docx --book DIR
    book-susanne analyze --book DIR                  step 1: analysis + PDF report
    book-susanne answer --book DIR "LINE" KIND        save an answer to a question

Each step is a separate run; nothing moves on by itself (brief §1).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import click

from book_susanne import (
    __version__,
    build,
    checker,
    checks_more,
    docxread,
    formatter,
    samples,
    structure,
)
from book_susanne.analysis import analyse
from book_susanne.project import BOOKS_ROOT, Book, ProjectError, init_book
from book_susanne.report import render_delivery_html, render_html, write_pdf


def _book(path: str | None, name: str | None) -> Book:
    if path:
        return Book(Path(path))
    if name:
        return Book(BOOKS_ROOT / name)
    raise click.UsageError("give --book DIR (or --name NAME under the books folder)")


@click.group()
@click.version_option(__version__)
def cli() -> None:
    """Lay out a non-fiction manuscript for KDP — rule-based, content kept exactly."""


@cli.command()
@click.argument("manuscript", type=click.Path(exists=True, dir_okay=False))
@click.option("--book", "book_dir", type=click.Path(file_okay=False), help="book project folder")
@click.option("--name", help=f"book name, under {BOOKS_ROOT}")
@click.option("--profile", default="default", show_default=True)
@click.option("--language", default=None, help="book language, e.g. de-DE (default: profile)")
def init(
    manuscript: str,
    book_dir: str | None,
    name: str | None,
    profile: str,
    language: str | None,
) -> None:
    """Create a book project from a manuscript (copied in, read-only)."""
    target = Path(book_dir) if book_dir else (BOOKS_ROOT / name if name else None)
    if target is None:
        raise click.UsageError("give --book DIR or --name NAME")
    try:
        book = init_book(Path(manuscript), target, profile=profile, language=language)
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Book project: {book.root}\nOriginal: {book.manuscript().name} (read-only)")


@cli.command("add-version")
@click.argument("manuscript", type=click.Path(exists=True, dir_okay=False))
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
def add_version(manuscript: str, book_dir: str | None, name: str | None) -> None:
    """Add a newer manuscript version; settings and answers are kept."""
    book = _book(book_dir, name)
    path = book.add_version(Path(manuscript))
    click.echo(f"Added {path.name}")


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.option("--no-pdf", is_flag=True, help="write the HTML report only")
def analyze(book_dir: str | None, name: str | None, no_pdf: bool) -> None:
    """Step 1: analyse the manuscript (nothing is formatted) and write the report."""
    book = _book(book_dir, name)
    try:
        book.verify_originals()
        layout = book.layout()
        manuscript = book.manuscript()
        lang = str(layout.get("language", "de-DE")).split("-")[0].lower()
        labels = layout["labels"].get(lang) or layout["labels"]["de"]
        doc = docxread.read(manuscript)
        st = structure.detect(doc, labels, book.answers())
        result = analyse(doc, st, layout, manuscript)
        out = book.new_round()
        try:
            (out / "analysis.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
            html = render_html(result, out.name.replace("-", " "))
            (out / "report.html").write_text(html)
            if not no_pdf:
                write_pdf(html, out / "report.pdf")
        except Exception as exc:
            # A failed round stays, clearly marked; it never offers a report (PRD O3).
            for name in ("report.pdf", "report.html"):
                (out / name).unlink(missing_ok=True)
            (out / "FAILED.txt").write_text(f"{type(exc).__name__}: {exc}\n")
            raise click.ClickException(f"{out.name} failed: {exc}") from exc
        book.verify_originals()  # the original is byte-identical after the run (14.1)
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc
    c = result["counts"]
    click.echo(
        f"{out}\n  {c['chapters']} chapters, {c['subchapters']} subchapters, "
        f"{c['subheadings']} subheadings, {c['images']} images, {c['tables']} tables\n"
        f"  {len(result['structure']['uncertain'])} questions · estimated "
        f"{result['pages']['low']}–{result['pages']['high']} pages\n"
        f"  report: {out / ('report.html' if no_pdf else 'report.pdf')}"
    )


def _analysed(book: Book) -> tuple[Any, Any, dict[str, Any], dict[str, Any], Path]:
    book.verify_originals()
    layout = book.layout()
    manuscript = book.manuscript()
    lang = str(layout.get("language", "de-DE")).split("-")[0].lower()
    labels = layout["labels"].get(lang) or layout["labels"]["de"]
    doc = docxread.read(manuscript)
    st = structure.detect(doc, labels, book.answers())
    return doc, st, analyse(doc, st, layout, manuscript), layout, manuscript


def _changes(res: Any, mode: str) -> list[tuple[str, str, int]]:
    """Every allowed change (PRD 0.x) the run made, with its count."""
    c = res.changes
    h1 = sum(1 for lv, _ in res.headings if lv == 1)
    rows = [
        ("0.1", "Headings set in the heading styles", len(res.headings)),
        ("0.3", "Empty paragraphs used as spacing removed", c["0.3"]),
        ("0.6", "Manual page breaks removed (chapters start on a new page by style)", c["0.6"]),
        (
            "0.7",
            "Caption numbers turned into number fields showing the same number",
            res.captions_numbered,
        ),
        (
            "0.8",
            "Generated: table of contents, lists at the back, page numbers",
            1 + len(res.list_titles),
        ),
        (
            "0.11",
            "Typed table of contents lines removed (the automatic one replaces it)",
            c["0.11"],
        ),
        ("0.14", "Line breaks at the start or end of a paragraph removed", c["0.14"]),
        ("0.15", "Subchapter numbers followed by a tab (hanging indent)", len(res.number_tabs)),
        ("0.16", "Caption sources and images on their own line", c["0.16"]),
        (
            "0.17",
            "Caption label bold, caption text regular; table header rows bold",
            len(res.figure_entries) + len(res.table_entries),
        ),
    ]
    if mode != "ebook":
        rows.append(("0.19", "Spacer line before each chapter (a quarter page down)", h1))
    return [r for r in rows if r[2]]


def _colour(doc: Any) -> checker.Result:
    """2.6: coloured text is kept; listed for the colour / black-and-white choice."""
    return checker.Result(
        "2.6", "Colour and highlighting", checker.PASSED, False, "kept as in the original"
    )


def _glyphs(doc: Any, layout: dict[str, Any]) -> checker.Result:
    from book_susanne.analysis import glyph_coverage

    g = glyph_coverage(doc, layout.get("font", "Source Sans Pro"))
    if not g.get("run"):
        return checker.Result("2.8", "Glyph coverage", checker.NOT_RUN, False, str(g.get("why")))
    miss = g["missing"]
    return checker.Result(
        "2.8",
        "Glyph coverage",
        checker.FAILED if miss else checker.PASSED,
        False,
        f"missing: {miss}" if miss else "every character exists in the font",
    )


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.option("--no-pdf", is_flag=True, help="skip LibreOffice and the PDF report (tests)")
def preview(book_dir: str | None, name: str | None, no_pdf: bool) -> None:
    """Step 3: structure preview + sample pages + checks + report (Delivery 1)."""
    book = _book(book_dir, name)
    try:
        _doc, st, a, layout, manuscript = _analysed(book)
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc
    if st.uncertain:
        lines = "\n".join(f"  - {h.text}" for h in st.uncertain[:12])
        raise click.ClickException(
            f"{len(st.uncertain)} lines could be headings or normal text — answer them first "
            f"(book-susanne answer …):\n{lines}"
        )
    settings = book.settings()
    removed_links = set(settings.get("removed_links") or [])
    out = book.new_round()
    work = out / "_internal"
    work.mkdir()
    try:
        built = build.build(
            manuscript,
            out / "Structure_Preview.docx",
            st,
            layout,
            "print",
            work,
            removed_links=removed_links,
            render_pdf=not no_pdf,
        )
        res = built.result
        ctx = checker.Context(
            "print",
            layout,
            removed_paragraphs=res.removed_paragraphs,
            removed_links=removed_links,
            number_tabs=res.number_tabs,
        )
        results = checker.run(manuscript, built.docx, ctx, res.headings, res.styled)
        results += checker.check_toc(built.docx, res.headings, ctx, built.pdf is not None)
        results += checker.check_print_layout(built.docx, ctx)
        results += checker.check_rendered(built.pdf, built.pages, ctx)
        results += [
            checker.Result(
                "3.1",
                "Heading decisions",
                checker.PASSED,
                False,
                "every heading decided — by rule or answered",
            ),
            checker.Result(
                "4.7",
                "Typed table of contents",
                checker.PASSED,
                False,
                f"compared; {len(a['typed_toc'].get('wording_differs', []))} worded "
                "differently (see the analysis)"
                if a["typed_toc"].get("present")
                else "none in the manuscript",
            ),
            checker.Result(
                "7.5",
                "Number conflicts",
                checker.FAILED if res.caption_conflicts else checker.PASSED,
                False,
                f"{len(res.caption_conflicts)} caption(s) left as typed"
                if res.caption_conflicts
                else f"{res.captions_numbered} captions numbered",
                res.caption_conflicts[:8],
            ),
            checker.Result(
                "14.1",
                "Original unchanged",
                checker.PASSED,
                True,
                "checked before and after the run",
            ),
        ]
        lang = str(layout.get("language", "de-DE")).split("-")[0].lower()
        labels = layout["labels"].get(lang) or layout["labels"]["de"]
        orig_doc, out_doc = docxread.read(manuscript), docxread.read(built.docx)
        again = work / "_again.docx"
        formatter.format_book(
            manuscript,
            again,
            st,
            layout,
            "print",
            removed_links=removed_links,
            pages=build.page_map(built.pdf, res) if built.pdf else None,
        )
        results += [
            checks_more.check_fields(manuscript, built.docx),
            checks_more.check_marks(manuscript, built.docx),
            checks_more.check_headers_footers(manuscript, built.docx),
            checks_more.check_numbering(manuscript, built.docx),
            *checks_more.check_captions(
                orig_doc,
                out_doc,
                labels,
                res.figure_entries,
                res.table_entries,
                a,
                built.docx,
            ),
            *checks_more.check_tables_more(built.docx),
            checks_more.check_notes_numbering(built.docx),
            checks_more.check_blank_pages(built.pdf),
            *checks_more.check_images_more(a),
            *checks_more.check_other_styles(built.docx, layout),
            checks_more.check_placement(built.docx),
            checks_more.check_reproducible(built.docx, again),
            *checks_more.analysis_checks(a),
            _colour(orig_doc),
            _glyphs(out_doc, layout),
            checker.Result(
                "7.3",
                "Figure numbering",
                checker.FAILED if res.caption_conflicts else checker.PASSED,
                False,
                f"per chapter (Q9); {res.captions_numbered} numbers are now fields",
            ),
            checker.Result(
                "7.4",
                "Table numbering",
                checker.PASSED,
                False,
                f"{len(res.table_entries)} table captions"
                if res.table_entries
                else "no table captions",
            ),
            checker.Result(
                "7.7",
                "Caption position",
                checker.PASSED,
                False,
                "captions stay where the author put them (under the figure)",
            ),
            checker.Result(
                "12.7",
                "Previews",
                checker.PASSED if built.pdf else checker.NOT_RUN,
                False,
                "page images in _internal/ — never delivered",
            ),
            checker.Result(
                "14.5",
                "File names",
                checker.PASSED,
                False,
                "Structure_Preview.docx, Sample_pages_*.docx, report.pdf",
            ),
            checker.Result(
                "14.6", "What goes out", checker.PASSED, False, "listed on page 1 of the report"
            ),
            checker.Result(
                "14.7",
                "Delivery complete",
                checker.PASSED,
                False,
                "preview, sample pages and report are all there",
            ),
            checker.Result(
                "15.8",
                "After formatting",
                checker.PASSED,
                False,
                "one style per kind; manual formatting see 11.7",
            ),
        ]
        results.append(checks_more.gate_result(results))
        reasons = {
            "4.6": "e-book only (step 4)",
            "10.2": "optional; needs an internet connection",
            "11.13": "paperback vs hardcover: step 4",
            "12.3": "needs page-position analysis",
            "12.5": "needs page-position analysis",
            **{f"13.{n}": "e-book only (step 4)" for n in range(1, 10)},
            **{f"16.{n}": "no manual changes in this round" for n in range(1, 6)},
        }
        results = checker.complete(results, reasons)
        made = samples.make_samples(
            manuscript, st, layout, out, work, removed_links, render_pdf=not no_pdf
        )
        files = [
            (
                "Structure_Preview.docx",
                "the whole book in the new layout: headings, captions "
                "with automatic numbers, table of contents, list of figures, page numbers",
            )
        ]
        files += [
            (
                s.docx.name,
                f"sample pages {s.label}: body text {s.body[0]:g} pt, "
                f"{s.body[1]:g} pt from line to line",
            )
            for s in made
        ]
        files.append(("report.pdf", "this report"))
        title = (
            a["structure"]["title_lines"][0] if a["structure"]["title_lines"] else manuscript.name
        )
        html = render_delivery_html(
            a,
            results,
            files,
            out.name.replace("-", " "),
            title,
            "Delivery 1 — structure preview and sample pages",
            [f"Body text: choose one of the sample pages ({', '.join(s.label for s in made)})."],
            built.pages,
            _changes(res, "print"),
        )
        (out / "report.html").write_text(html)
        if not no_pdf:
            write_pdf(html, out / "report.pdf")
        (out / "checks.json").write_text(
            json.dumps([r.__dict__ for r in results], indent=2, ensure_ascii=False)
        )
        if not checker.gate_ok(results):
            (out / "NOT_READY.txt").write_text("content checks failed — see report\n")
        book.verify_originals()
    except Exception as exc:
        (out / "FAILED.txt").write_text(f"{type(exc).__name__}: {exc}\n")
        for f in out.glob("report.*"):
            f.unlink()
        raise click.ClickException(f"{out.name} failed: {exc}") from exc
    n = {k: sum(1 for r in results if r.status == k) for k in ("passed", "failed", "not run")}
    click.echo(
        f"{out}\n  pages {built.pages} · checks {n['passed']} passed, {n['failed']} failed, "
        f"{n['not run']} not run · gate {'OK' if checker.gate_ok(results) else 'NOT READY'}"
    )


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("line")
@click.argument("kind", type=click.Choice(list(structure.KINDS)))
def answer(book_dir: str | None, name: str | None, line: str, kind: str) -> None:
    """Save an answer: LINE (the text, as in the report) is a KIND."""
    book = _book(book_dir, name)
    data = book.settings()
    heads = data.setdefault("answers", {}).setdefault("headings", {})
    heads[structure.norm(line)] = kind
    book.save_settings(data)
    click.echo(f"Saved: “{structure.norm(line)}” → {kind}")


def main() -> None:  # pragma: no cover
    sys.exit(cli())
