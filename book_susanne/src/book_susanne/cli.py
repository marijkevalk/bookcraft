"""Command line (PRD F10): what Marijke runs until the web page exists (F12).

    book-susanne init MANUSCRIPT.docx --book DIR     create a book project
    book-susanne add-version MANUSCRIPT.docx --book DIR
    book-susanne analyze --book DIR                  step 1: analysis + PDF report
    book-susanne answer --book DIR "LINE" KIND        save an answer to a question
    book-susanne preview --book DIR                  step 3: Delivery 1 (preview + samples)
    book-susanne approve --book DIR ROUND --by NAME [--body B]
    book-susanne format --book DIR                   step 4: Delivery 2 (three DOCX files)
    book-susanne print-pdf --book DIR                phase 2: print PDFs (after approval)
    book-susanne images --book DIR                   the images: number, caption, dpi
    book-susanne swap-image --book DIR 3.1 FILE      put a delivered image in place (F7)
    book-susanne upload --book DIR EDITED.docx       carry hand edits over (F13)
    book-susanne keep-layout --book DIR L1 here|kind  keep a hand-made layout change

Each step is a separate run; nothing moves on by itself (brief §1).
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click

from book_susanne import (
    __version__,
    build,
    checker,
    checks_more,
    deliver,
    docxread,
    formatter,
    inventory,
    manual,
    pdfcheck,
    printpdf,
    render,
    samples,
    structure,
)
from book_susanne import report as report_mod
from book_susanne.analysis import analyse
from book_susanne.project import BOOKS_ROOT, Book, ProjectError, init_book, sha256
from book_susanne.report import render_delivery_html, render_html, write_pdf
from book_susanne.structure import Structure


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
        st = structure.detect(doc, labels, book.answers(), layout.get("detection"))
        result = analyse(doc, st, layout, manuscript)
        out = book.new_round()
        try:
            (out / "analysis.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
            html = render_html(result, out.name.replace("-", " "))
            (out / "report.html").write_text(html)
            items = inventory.classify(manuscript, st, layout)
            (out / "Element_Inventory.json").write_text(json.dumps(items, ensure_ascii=False))
            inv = inventory.render_html(
                items,
                layout,
                _title(result, manuscript),
                out.name.replace("-", " "),
            )
            (out / "Element_Inventory.html").write_text(inv)
            if not no_pdf:
                write_pdf(html, out / "report.pdf")
                write_pdf(inv, out / "Element_Inventory.pdf")
        except Exception as exc:
            # A failed round stays, clearly marked; it never offers a report (PRD O3).
            for name in (
                "report.pdf",
                "report.html",
                "Element_Inventory.pdf",
                "Element_Inventory.html",
                "Element_Inventory.json",
            ):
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
        f"  {len(result['structure']['uncertain'])} headings decided by the tool · estimated "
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
    st = structure.detect(doc, labels, book.answers(), layout.get("detection"))
    return doc, st, analyse(doc, st, layout, manuscript), layout, manuscript


def _swaps(book: Book) -> dict[str, Path]:
    try:
        return book.swaps()
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc


def _swap_notes(book: Book) -> list[str]:
    """0.10: every swapped image, old and new file."""
    return [
        f"Image #{s['image']} ({s.get('caption') or 'no caption'}) swapped for "
        f"{Path(s['file']).name} — {s['dpi']} dpi at its print size."
        for s in book.settings().get("image_swaps") or []
    ]


def _image_number(which: str, images: list[dict[str, Any]]) -> int:
    """'#5' or '5' (the image number in the report) or a caption number ('3.1',
    'Abbildung 3.1')."""
    w = which.strip()
    if re.fullmatch(r"#?\d+", w):
        n = int(w.lstrip("#"))
        if not 1 <= n <= len(images):
            raise click.BadParameter(f"there is no image #{n} (1–{len(images)})")
        return n
    num = re.search(r"(\d+(?:\.\d+)*)\s*$", w)
    hits = [
        i["n"] for i in images if num and i["caption"] and i["caption"].endswith(" " + num.group(1))
    ]
    if len(hits) != 1:
        raise click.BadParameter(
            f"{len(hits)} images match “{which}” — use the image number from the report (#N)"
        )
    return int(hits[0])


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
def images(book_dir: str | None, name: str | None) -> None:
    """List the book's images: number, caption, resolution, swapped or not."""
    book = _book(book_dir, name)
    _doc, _st, a, _layout, _ms = _analysed(book)
    swapped = {s["image"]: s for s in book.settings().get("image_swaps") or []}
    for i in a["images"]:
        s = swapped.get(i["n"])
        state = f"swapped → {Path(s['file']).name} ({s['dpi']} dpi)" if s else f"{i['dpi']} dpi"
        click.echo(f"#{i['n']:<3} {i['caption'] or '(no caption)':<22} {state}")


@cli.command("swap-image")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("which")
@click.argument("image_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--new-shape", is_flag=True, help="accept a file of a different shape")
def swap_image(
    book_dir: str | None, name: str | None, which: str, image_file: str, new_shape: bool
) -> None:
    """Put a better image file the client delivered in place of image WHICH (F7)."""
    from PIL import Image, UnidentifiedImageError

    book = _book(book_dir, name)
    _doc, _st, a, _layout, manuscript = _analysed(book)
    placed = checker._images(manuscript)
    if len(placed) != len(a["images"]):
        raise click.ClickException("the images could not be matched up — swap by hand")
    n = _image_number(which, a["images"])
    info, orig = a["images"][n - 1], placed[n - 1]
    try:
        with Image.open(image_file) as im:
            w, h = im.size
    except (UnidentifiedImageError, OSError) as exc:
        raise click.ClickException(f"not an image file: {exc}") from exc
    if abs(w / h - orig.ratio) > 0.02 * orig.ratio and not new_shape:
        raise click.ClickException(
            f"the new file is {w} × {h} px — a different shape from image #{n} "
            f"(width/height {orig.ratio:.2f} vs {w / h:.2f}); crop it to the same shape, "
            "or add --new-shape (the width stays, the height changes)"
        )
    dpi = round(w / (info["final_cm"][0] / 2.54)) if info["final_cm"][0] else 0
    stored = book.add_image(orig.sha, Path(image_file))
    settings = book.settings()
    swaps = [s for s in settings.get("image_swaps") or [] if s["original_sha"] != orig.sha]
    swaps.append(
        {
            "image": n,
            "caption": info["caption"],
            "original_sha": orig.sha,
            "file": str(stored.relative_to(book.root)),
            "sha256": sha256(stored),
            "dpi": dpi,
            "date": datetime.now(UTC).date().isoformat(),
        }
    )
    settings["image_swaps"] = swaps
    book.save_settings(settings)
    warn = "" if dpi >= a.get("min_image_dpi", 300) else " — still below 300 dpi"
    click.echo(f"image #{n} ({info['caption'] or 'no caption'}) → {stored.name}: {dpi} dpi{warn}")


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("uploaded", type=click.Path(exists=True, dir_okay=False))
def upload(book_dir: str | None, name: str | None, uploaded: str) -> None:
    """A delivered file the user edited in Word (F13): list every change and
    carry the text changes into a new manuscript version."""
    book = _book(book_dir, name)
    try:
        book.verify_originals()
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc
    if not uploaded.lower().endswith(".docx"):
        raise click.ClickException("only .docx files can be uploaded")
    kept = manual.copy_for_upload(Path(uploaded), book.root / "uploads")
    settings = book.settings()
    entries = list(settings.get("manual_changes") or [])
    tag = manual.read_tag(kept)
    today = datetime.now(UTC).date().isoformat()
    if tag is None:
        version = book.add_version(kept)
        entries.append({"upload": kept.name, "from": None, "date": today, "changes": []})
        settings["manual_changes"] = entries
        book.save_settings(settings)
        click.echo(f"no tag: this file is now manuscript version {version.name} (16.1)")
        return
    tag_book, round_name, kind = tag
    if tag_book != book.root.name:
        raise click.ClickException(f"this file was delivered for book “{tag_book}”, not this one")
    delivered = book.root / "rounds" / round_name / manual.KIND_FILES[kind]
    if not delivered.exists():
        raise click.ClickException(f"the delivered file {delivered.name} is missing")
    changes = manual.find_changes(delivered, kept)
    if not changes:
        click.echo(f"no changes against {round_name} ({kind})")
        return
    previous = book.manuscript()
    scratch = book.root / "uploads" / f"{kept.stem}-manuscript.docx"
    carried = manual.carry(changes, previous, scratch)
    new_version = book.add_version(scratch) if carried else None
    if carried:
        scratch.unlink()
    settings = book.settings()  # (re-read: add_version wrote versions)
    answers = (settings.setdefault("answers", {}) or {}).setdefault("headings", {}) or {}
    for c in changes:
        kind_answer = manual.heading_answer(c) if c.kind == "layout" else None
        if kind_answer:
            answers[structure.norm(c.old)] = kind_answer
    settings["answers"]["headings"] = answers
    entries.append(
        {
            "upload": kept.name,
            "from": f"{round_name} {kind}",
            "date": today,
            "previous": previous.name,
            "version": new_version.name if new_version else None,
            "reported": False,
            "changes": [c.as_dict() for c in changes],
        }
    )
    settings["manual_changes"] = entries
    book.save_settings(settings)
    for line in manual.summary(changes):
        click.echo(line)
    open_ = sum(1 for c in changes if not c.carried)
    click.echo(
        f"{sum(1 for c in changes if c.carried)} of {len(changes)} change(s) carried"
        + (f" into manuscript version {new_version.name}" if new_version else "")
        + (f"; {open_} need you" if open_ else "")
    )


def _find_change(book: Book, change_id: str) -> tuple[dict[str, Any], int, manual.Change]:
    """The newest upload's layout change with this id that waits for a decision."""
    settings = book.settings()
    for e in reversed(settings.get("manual_changes") or []):
        for k, c in enumerate(e.get("changes") or []):
            open_ = not c["carried"] and not str(c.get("note", "")).startswith(manual.DROPPED)
            if c["id"] == change_id.upper() and c["kind"] == "layout" and open_:
                return settings, k, manual.Change(**c)
    raise click.ClickException(f"no open layout change {change_id}")


def _save_change(book: Book, settings: dict[str, Any], change: manual.Change) -> None:
    for e in reversed(settings.get("manual_changes") or []):
        for k, c in enumerate(e.get("changes") or []):
            if c["id"] == change.id and c["old"] == change.old and c["kind"] == "layout":
                e["changes"][k] = change.as_dict()
                e["reported"] = False  # the next delivery reports the decision
                book.save_settings(settings)
                return


@cli.command("keep-layout")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("change_id")
@click.argument("scope", type=click.Choice(["here", "kind"]))
def keep_layout(book_dir: str | None, name: str | None, change_id: str, scope: str) -> None:
    """Keep a hand-made layout change (F13): only HERE, or for every paragraph of its KIND."""
    book = _book(book_dir, name)
    settings, _k, change = _find_change(book, change_id)
    try:
        where, value = manual.setting_for(change, scope)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if where == "here":
        here = [x for x in settings.get("layout_here") or [] if x["text"] != value["text"]]
        settings["layout_here"] = [*here, value]
        change.note = "kept for this paragraph"
    elif "body" in value and settings.get("body"):
        size = value["body"]["size_pt"]
        settings["body"] = [size, settings["body"][1]]  # the approved body choice, new size
        change.note = f"kept: body text {size:g} pt"
    else:
        from book_susanne.project import deep_merge

        settings["overrides"] = deep_merge(settings.get("overrides") or {}, value)
        section, vals = next(iter(value.items()))
        change.note = f"kept for every {section} paragraph: {vals}"
    change.carried = True
    _save_change(book, settings, change)
    click.echo(f"{change.id}: {change.note} — in the next delivery")


@cli.command("drop-layout")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("change_id")
def drop_layout(book_dir: str | None, name: str | None, change_id: str) -> None:
    """Don't keep a hand-made layout change (F13)."""
    book = _book(book_dir, name)
    settings, _k, change = _find_change(book, change_id)
    change.note = f"{manual.DROPPED} by you — the agreed layout stays"
    _save_change(book, settings, change)
    click.echo(f"{change.id}: {change.note}")


def _manual(book: Book, outputs: list[Path]) -> tuple[list[checker.Result], list[str]]:
    """16.x results and report lines for uploads since the last delivery."""
    entries = [e for e in book.settings().get("manual_changes") or [] if not e.get("reported")]
    if not entries:
        return [], []
    changes = [manual.Change(**c) for e in entries for c in e.get("changes", [])]
    return manual.checks(book.root, entries, outputs), [
        "<b>Manual changes</b> (F13): " + line for line in manual.summary(changes)
    ]


def _mark_reported(book: Book) -> None:
    settings = book.settings()
    for e in settings.get("manual_changes") or []:
        e["reported"] = True
    book.save_settings(settings)


def _ready(book: Book) -> tuple[Structure, dict[str, Any], dict[str, Any], Path]:
    """A fresh analysis. Where a line is uncertain the tool's best pick stands
    (listed at the top of the report); a saved answer overrides it."""
    try:
        _doc, st, a, layout, manuscript = _analysed(book)
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc
    if st.uncertain:
        click.echo(
            f"{len(st.uncertain)} heading(s) decided by the tool — listed at the top of the "
            "report; book-susanne answer … overrides a pick"
        )
    return st, a, layout, manuscript


def _title(a: dict[str, Any], manuscript: Path) -> str:
    lines = a["structure"]["title_lines"]
    return str(lines[0]) if lines else manuscript.name


def _summary(out: Path, pages: int | None, results: list[checker.Result]) -> None:
    n = {k: sum(1 for r in results if r.status == k) for k in ("passed", "failed", "not run")}
    click.echo(
        f"{out}\n  pages {pages} · checks {n['passed']} passed, {n['failed']} failed, "
        f"{n['not run']} not run · gate {'OK' if checker.gate_ok(results) else 'NOT READY'}"
    )


DEFAULT_ERROR_LOG = "/srv/bookcraft/state/book-susanne-errors.log"


def log_problem(text: str) -> None:
    """Best effort: every failed step on the server also lands in one log, so a
    failure inside the deploy's smoke test is never lost."""
    try:
        with Path(os.environ.get("BOOK_SUSANNE_ERROR_LOG", DEFAULT_ERROR_LOG)).open("a") as f:
            stamp = datetime.now(UTC).isoformat(timespec="seconds")
            f.write(f"{stamp} {' '.join(sys.argv[1:])}\n  {text.strip()}\n")
    except OSError:
        pass


def _failed_round(out: Path, exc: Exception) -> click.ClickException:
    (out / "FAILED.txt").write_text(f"{type(exc).__name__}: {exc}\n")
    import traceback

    log_problem("".join(traceback.format_exception(exc))[-3000:])
    for f in out.glob("report.*"):
        f.unlink()
    return click.ClickException(f"{out.name} failed: {exc}")


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.option("--no-pdf", is_flag=True, help="skip LibreOffice and the PDF report (tests)")
def preview(book_dir: str | None, name: str | None, no_pdf: bool) -> None:
    """Step 3: structure preview + sample pages + checks + report (Delivery 1)."""
    book = _book(book_dir, name)
    st, a, layout, manuscript = _ready(book)
    removed_links = set(book.settings().get("removed_links") or [])
    swaps = _swaps(book)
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
            swaps=swaps,
        )
        deliver.tag(built.docx, book, out, "structure-preview")
        results = deliver.print_checks(
            manuscript, built, st, a, layout, removed_links, work, swaps=swaps
        )
        made = samples.make_samples(
            manuscript, st, layout, out, work, removed_links, render_pdf=not no_pdf, swaps=swaps
        )
        results += [
            checker.Result(
                "14.5",
                "File names",
                checker.PASSED,
                False,
                "Structure_Preview.docx, Sample_pages_*.docx, report.pdf",
            ),
            checker.Result("14.6", "What goes out", checker.PASSED, False, "listed on page 1"),
            checker.Result(
                "14.7", "Delivery complete", checker.PASSED, False, "preview, samples, report"
            ),
        ]
        m_res, m_notes = _manual(book, [built.docx])
        results += m_res
        results = deliver.finish(
            results,
            {
                "4.6": "e-book only (Delivery 2)",
                "11.13": "paperback vs hardcover: Delivery 2",
                **{f"13.{n}": "e-book only (Delivery 2)" for n in range(1, 10)},
            },
        )
        files = [
            deliver.describe(
                built.docx,
                "the whole book in the new layout: headings, captions with automatic numbers, "
                "table of contents, list of figures, page numbers",
                built.pages,
            )
        ]
        files += [
            deliver.describe(
                s.docx,
                f"sample pages {s.label}: body text {s.body[0]:g} pt, "
                f"{s.body[1]:g} pt from line to line",
            )
            for s in made
        ]
        files.append(("report.pdf", "this report"))
        html = render_delivery_html(
            a,
            [("Structure preview", results)],
            files,
            out.name.replace("-", " "),
            _title(a, manuscript),
            "Delivery 1 — structure preview and sample pages",
            [
                "Body text: choose one of the sample pages "
                f"({', '.join(s.label for s in made)}) — then book-susanne approve.",
                *_swap_notes(book),
                *m_notes,
            ],
            built.pages,
            deliver.changes(built.result, "print"),
            hyphens=render.hyphenated_words(built.pdf) if built.pdf else None,
        )
        (out / "report.html").write_text(html)
        if not no_pdf:
            write_pdf(html, out / "report.pdf")
        deliver.record(out, book, 1, files, [("Structure preview", results)], layout)
        _mark_reported(book)
        book.verify_originals()
    except Exception as exc:
        raise _failed_round(out, exc) from exc
    _summary(out, built.pages, results)


def _body_choice(value: str, layout: dict[str, Any]) -> tuple[float, float]:
    """'B' (a sample-page letter) or '10.5/14' (size / line distance in pt)."""
    variants = [tuple(v) for v in layout["body"].get("variants", [])]
    if re.fullmatch(r"[A-Za-z]", value):
        k = ord(value.upper()) - ord("A")
        if not 0 <= k < len(variants):
            raise click.BadParameter(f"no sample page {value}")
        size, line = variants[k]
        return float(size), float(line)
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*", value)
    if not m:
        raise click.BadParameter("give a sample-page letter (A, B, C) or size/line, e.g. 10.5/14")
    return float(m.group(1)), float(m.group(2))


@cli.command()
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("round_name")
@click.option("--by", "by", required=True, help="who approved, e.g. the client's first name")
@click.option("--body", help="the chosen body text: sample page letter or size/line")
def approve(
    book_dir: str | None, name: str | None, round_name: str, by: str, body: str | None
) -> None:
    """Record the client's approval of a delivery (PRD O6)."""
    book = _book(book_dir, name)
    rdir = book.root / "rounds" / round_name
    info_path = rdir / "round.json"
    if not info_path.exists():
        raise click.ClickException(f"{round_name} is not a delivery (no round.json)")
    info = json.loads(info_path.read_text())
    if not info.get("gate"):
        raise click.ClickException(f"{round_name} did not pass its content checks — not approvable")
    settings = book.settings()
    if body:
        size, line = _body_choice(body, book.layout())
        settings["body"] = [size, line]
    approvals = list(settings.get("approvals") or [])
    approvals.append(
        {
            "round": round_name,
            "delivery": info["delivery"],
            "by": by,
            "date": datetime.now(UTC).date().isoformat(),
        }
    )
    settings["approvals"] = approvals
    book.save_settings(settings)
    click.echo(f"approved: {round_name} (delivery {info['delivery']}) by {by}")


@cli.command("format")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.option("--no-pdf", is_flag=True, help="skip LibreOffice and the PDF report (tests)")
def format_cmd(book_dir: str | None, name: str | None, no_pdf: bool) -> None:
    """The formatted e-book + paperback DOCX + checks + report.

    One delivery (2026-11-30): no approval gate — the body text is the stored
    choice (book-susanne approve … --body X) or else the profile's proposal.
    E-book + paperback since 2026-12-05 (Marijke): the paperback is the
    reviewed e-book with mirrored print margins, centred page numbers and
    embedded fonts; the e-book itself carries no page numbers. No hardcover."""
    book = _book(book_dir, name)
    settings = book.settings()
    st, a, layout, manuscript = _ready(book)
    if settings.get("body"):
        size, line = (float(x) for x in settings["body"])
    else:
        prop = a["proposals"]["body"]
        size, line = float(prop["size_pt"]), float(prop["line_pt"])
    removed_links = set(settings.get("removed_links") or [])
    swaps = _swaps(book)
    out = book.new_round()
    work = out / "_internal"
    work.mkdir()
    try:
        # the paperback first: the two-pass render pre-fills its contents and
        # list page numbers (2026-11-30 — Word was expected to fill them on
        # opening, which proved unreliable); then mirrored margins, the
        # centred page-number footer and the embed flag go on
        paper_docx = out / "Paperback_Formatted.docx"
        paper = build.build(
            manuscript,
            paper_docx,
            st,
            layout,
            "ebook",
            work,
            body=(size, line),
            removed_links=removed_links,
            render_pdf=not no_pdf,
            swaps=swaps,
        )
        pres = paper.result
        formatter.paperback_setup(paper_docx, layout)
        deliver.tag(paper_docx, book, out, "paperback")
        # the e-book: the same book without page numbers anywhere — no
        # footer, no numbers in the contents or the lists (2026-12-05)
        ebook = out / "Ebook_Formatted.docx"
        built_e = build.build(
            manuscript,
            ebook,
            st,
            layout,
            "ebook",
            work,
            body=(size, line),
            removed_links=removed_links,
            render_pdf=False,
            swaps=swaps,
            toc_numbers=False,
        )
        eres = built_e.result
        deliver.tag(ebook, book, out, "ebook")

        files_ok = [
            checker.Result(
                "14.5",
                "File names",
                checker.PASSED,
                False,
                "Ebook_Formatted.docx, Paperback_Formatted.docx",
            ),
            checker.Result("14.6", "What goes out", checker.PASSED, False, "listed on page 1"),
            checker.Result(
                "14.7",
                "Delivery complete",
                checker.PASSED,
                False,
                "the e-book, the paperback, report, settings, tool version",
            ),
        ]
        p_ctx = checker.Context(
            "ebook",
            layout,
            removed_paragraphs=pres.removed_paragraphs,
            removed_links=removed_links,
            number_tabs=pres.number_tabs,
            swapped_images=pres.swapped,
            colon_headings=pres.colon_headings,
            quote_italics=pres.quote_italics,
            split_sources=pres.split_sources,
            attr_tails=pres.attr_tails,
        )
        p_all = deliver.ebook_checks(
            manuscript,
            paper_docx,
            pres,
            st,
            a,
            layout,
            removed_links,
            work,
            (size, line),
            swaps,
            pages=paper.toc_pages,
        )
        p_res = [r for r in p_all if r.id not in ("13.8", "13.1", "14.4")]
        p_res += checker.check_paperback(paper_docx, p_ctx)
        # reproducible for the paperback: the numbered book again + the same
        # mirror step, compared whole
        again = work / "paperback-again.docx"
        formatter.format_book(
            manuscript,
            again,
            st,
            layout,
            "ebook",
            body=(size, line),
            removed_links=removed_links,
            pages=paper.toc_pages,
            swaps=swaps,
        )
        formatter.paperback_setup(again, layout)
        p_res.append(checks_more.check_reproducible(paper_docx, again))

        e_res = deliver.ebook_checks(
            manuscript,
            ebook,
            eres,
            st,
            a,
            layout,
            removed_links,
            work,
            (size, line),
            swaps,
            pages=None,
            toc_numbers=False,
        )
        ebook_only = {
            "4.4": "the e-reader numbers its own pages; the file carries numbers for the review",
            "11.13": "print only",
            **{f"11.{n}": "print only" for n in range(1, 13)},
            **{f"12.{n}": "print only — an e-book has no fixed pages" for n in range(1, 8)},
            "6.6": "print only",
            "6.13": "print only — see the paperback",
            "8.6": "print only — an e-book has no pages",
        }
        paperback_skips = {
            **ebook_only,
            "4.4": "centred page numbers on every body page — see 11.2",
            "13.1": "the paperback carries its page-number footer on purpose",
            "13.8": "the paperback mirrors its pages on purpose",
        }
        m_res, m_notes = _manual(book, [paper_docx, ebook])
        p_res = deliver.finish([*p_res, *files_ok, *m_res], paperback_skips)
        e_res = deliver.finish([*e_res, *files_ok, *m_res], ebook_only)
        files = [
            deliver.describe(ebook, "Kindle e-book"),
            deliver.describe(paper_docx, "paperback, 6 × 9 in, mirrored pages — the same interior"),
            ("report.pdf", "this report"),
            ("settings.yml, layout.yml", "the book's settings and the layout used"),
            ("TOOL_VERSION.txt", deliver.tool_version()),
        ]
        cc = report_mod.content_highlights(
            deliver.changes(eres, "ebook"),
            sorted(eres.colon_headings),
            list(eres.list_titles),
        )
        html = render_delivery_html(
            a,
            [("E-book", e_res), ("Paperback", p_res)],
            files,
            out.name.replace("-", " "),
            _title(a, manuscript),
            "The formatted book — e-book and paperback",
            [
                f"Body text {size:g} pt, {line:g} pt from line to line"
                + (" (stored choice)." if settings.get("body") else " (profile default)."),
                *_swap_notes(book),
                *m_notes,
            ],
            paper.pages,
            deliver.changes(eres, "ebook"),
            highlights=cc,
        )
        (out / "report.html").write_text(html)
        if not no_pdf:
            write_pdf(html, out / "report.pdf")
        sets = [("E-book", e_res), ("Paperback", p_res)]
        both = [*e_res, *p_res]
        # the overview the Home page shows, same blocks as the report's page 1
        (out / "overview.json").write_text(
            json.dumps(
                {
                    "ready": not any(r.gate and r.status != "passed" for r in both),
                    "pages": paper.pages,
                    "content_changes": cc,
                    "recommendations": report_mod.recommendations(a, e_res),
                    "tests": report_mod.tests_overview(both),
                },
                ensure_ascii=False,
            )
        )
        everything = both
        deliver.record(out, book, 2, files, sets, layout)
        _mark_reported(book)
        book.verify_originals()
    except Exception as exc:
        raise _failed_round(out, exc) from exc
    _summary(out, paper.pages, everything)


@cli.command("print-pdf")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
def print_pdf(book_dir: str | None, name: str | None) -> None:
    """Phase 2: print-ready PDFs of the approved paperback and hardcover (F11)."""
    book = _book(book_dir, name)
    settings = book.settings()
    approved = [x for x in settings.get("approvals") or [] if x.get("delivery") == 2]
    if not approved:
        raise click.ClickException(
            "Delivery 2 is not approved yet — the print PDFs come after it (O6): "
            "book-susanne approve ROUND --by NAME"
        )
    src = book.root / "rounds" / approved[-1]["round"]
    info = json.loads((src / "round.json").read_text())
    delivered = json.loads((src / "checks.json").read_text())
    if not isinstance(delivered, dict):  # a round from before checks were kept per file
        delivered = {}
    layout = book.layout()
    try:
        book.verify_originals()
        _doc, _st, a, _layout, _manuscript = _analysed(book)
    except ProjectError as exc:
        raise click.ClickException(str(exc)) from exc
    out = book.new_round()
    work = out / "_internal"
    work.mkdir()
    try:
        sets: list[tuple[str, list[checker.Result]]] = []
        files: list[tuple[str, str]] = []
        pages = None
        for kind, docx_name in (
            ("paperback", "Paperback_Formatted.docx"),
            ("hardcover", "Hardcover_Formatted.docx"),
        ):
            approved_docx = src / docx_name
            made = printpdf.make(approved_docx, out / f"{kind.title()}_Print.pdf", work / kind)
            results = pdfcheck.check_pdf(made.source, made.pdf, layout, kind, None)
            results = [r for r in results if r.id != "14.1"]
            unchanged = info.get("sha256", {}).get(docx_name) == sha256(approved_docx)
            same = printpdf.same_but_numbers(approved_docx, made.source, made.renumbered)
            if not unchanged:
                same = checker.Result(
                    "14.1",
                    "Approved file unchanged",
                    checker.FAILED,
                    True,
                    f"{docx_name} changed after it was delivered in {src.name}",
                )
            results.append(same)
            results += [
                checker.Result(
                    "14.5", "File names", checker.PASSED, False, f"{kind.title()}_Print.pdf"
                ),
                checker.Result("14.6", "What goes out", checker.PASSED, False, "listed on page 1"),
                checker.Result(
                    "14.7", "Delivery complete", checker.PASSED, False, "PDF, report, settings"
                ),
            ]
            # checks of the book file itself: their result from Delivery 2 — the PDF
            # is made from exactly that file (14.1) and says exactly the same (1.1)
            have = {r.id for r in results}
            for c in delivered.get(kind.title(), []):
                if c["id"] in have or c["id"] == "14.8" or c["id"].startswith(("12.", "4.4")):
                    continue
                results.append(
                    checker.Result(
                        c["id"],
                        c["title"],
                        c["status"],
                        c["gate"],
                        f"on the book file ({src.name}): {c['detail']}",
                        c["items"],
                    )
                )
            why = f"checked on the book file in {src.name} (Delivery 2)"
            reasons = {cid: why for cid, _, _ in checker.CATALOG}
            sets.append((f"{kind.title()} PDF", deliver.finish(results, reasons)))
            pages = render.page_count(made.pdf)
            files.append(
                deliver.describe(made.pdf, f"{kind}, print-ready, 6 × 9 in, fonts embedded", pages)
            )
        files += [
            ("report.pdf", "this report"),
            ("settings.yml, layout.yml", "the book's settings and the layout used"),
            ("TOOL_VERSION.txt", deliver.tool_version()),
        ]
        html = render_delivery_html(
            a,
            sets,
            files,
            out.name.replace("-", " "),
            _title(a, book.manuscript()),
            "Print PDFs — paperback and hardcover",
            [f"Made from {src.name}, approved by {approved[-1]['by']} on {approved[-1]['date']}."],
            pages,
        )
        (out / "report.html").write_text(html)
        write_pdf(html, out / "report.pdf")
        deliver.record(out, book, 3, files, sets, layout)
        book.verify_originals()
    except Exception as exc:
        raise _failed_round(out, exc) from exc
    _summary(out, pages, [r for _, rs in sets for r in rs])


@cli.command("set")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("key")
@click.argument("value")
def set_override(book_dir: str | None, name: str | None, key: str, value: str) -> None:
    """Set a per-book override (dotted KEY, e.g. detection.numbered_headings_only)."""
    import yaml as _yaml

    book = _book(book_dir, name)
    data = book.settings()
    node = data.setdefault("overrides", {})
    parts = [p for p in key.split(".") if p]
    if not parts:
        raise click.ClickException("empty key")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = _yaml.safe_load(value)
    book.save_settings(data)
    click.echo(f"{key} = {node[parts[-1]]!r}")


@cli.command("adopt")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("source")
def adopt(book_dir: str | None, name: str | None, source: str) -> None:
    """Take over another book's corrections (answers), e.g. for a re-upload."""
    book = _book(book_dir, name)
    other = _book(None, source)
    heads = (other.settings().get("answers") or {}).get("headings") or {}
    data = book.settings()
    data.setdefault("answers", {}).setdefault("headings", {}).update(heads)
    book.save_settings(data)
    click.echo(f"adopted {len(heads)} correction(s) from {source}")


@cli.command("profile")
@click.option("--book", "book_dir", type=click.Path(file_okay=False))
@click.option("--name")
@click.argument("profile_name")
def profile_cmd(book_dir: str | None, name: str | None, profile_name: str) -> None:
    """Switch the book to another layout profile (fails on an unknown one)."""
    from book_susanne.project import load_profile

    load_profile(profile_name)  # fail early
    book = _book(book_dir, name)
    data = book.settings()
    data["profile"] = profile_name
    book.save_settings(data)
    click.echo(f"profile: {profile_name}")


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
    try:
        cli(standalone_mode=False)
    except click.ClickException as exc:
        log_problem(exc.format_message())
        exc.show()
        sys.exit(exc.exit_code)
    except click.Abort:
        sys.exit(1)
