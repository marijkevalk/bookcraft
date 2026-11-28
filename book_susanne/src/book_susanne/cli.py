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

import click

from book_susanne import __version__, docxread, structure
from book_susanne.analysis import analyse
from book_susanne.project import BOOKS_ROOT, Book, ProjectError, init_book
from book_susanne.report import render_html, write_pdf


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
