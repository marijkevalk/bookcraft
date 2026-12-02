"""The report (PRD F9): one readable PDF per delivery, in English (I10).

This module renders the analysis part. Page 1 is the overview — what was
done, what needs a decision, the key numbers — and the details follow.
`render_html` is pure; `write_pdf` prints it with Chromium (Playwright).
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path
from typing import Any

KIND_NAME = {
    "chapter": "Chapter",
    "part": "Part (chapter level)",
    "subchapter": "Subchapter",
    "subheading": "Subheading",
    "text": "Normal text (kept as it is)",
}
HOW_NAME = {
    "rule": "by rule",
    "answered": "answered by you",
    "uncertain": "chosen by the tool",
}

CSS = """
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
* { box-sizing: border-box; }
body { font-family: "Source Sans Pro", "Source Sans 3", Helvetica, Arial, sans-serif;
       color: #1d2433; font-size: 10.5pt; line-height: 1.4; margin: 0; }
h1 { font-size: 21pt; margin: 0 0 2mm; }
h2 { font-size: 14pt; margin: 9mm 0 2.5mm; padding-bottom: 1.5mm; border-bottom: 1.5px solid #d7dbe3;
     break-after: avoid; }
h3 { font-size: 11.5pt; margin: 5mm 0 1.5mm; break-after: avoid; }
.sub { color: #5b6476; margin: 0 0 6mm; }
.box { border: 1px solid #d7dbe3; border-radius: 6px; padding: 3.5mm 4.5mm; margin: 0 0 4mm;
       break-inside: avoid; }
.box.decide { border-color: #e2b13c; background: #fff9ea; }
.box.ok { border-color: #8cc49a; background: #f1faf3; }
.box h3 { margin-top: 0; }
ul { margin: 1mm 0 0 0; padding-left: 5mm; }
li { margin: 0.6mm 0; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; margin: 1.5mm 0 3mm; }
th, td { border-bottom: 1px solid #e4e7ee; padding: 1.2mm 1.6mm; text-align: left; vertical-align: top; }
th { background: #f3f5f9; font-weight: 600; }
tr { break-inside: avoid; }
td.num, th.num { text-align: right; white-space: nowrap; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 2.5mm; margin: 2mm 0 4mm; }
.stat { border: 1px solid #e4e7ee; border-radius: 6px; padding: 2.5mm 3mm; }
.stat b { display: block; font-size: 15pt; }
.stat span { color: #5b6476; font-size: 8.5pt; }
.tag { display: inline-block; border-radius: 3px; padding: 0 1.5mm; font-size: 8pt; font-weight: 600; }
.tag.rule { background: #e6f2ea; color: #23633a; }
.tag.answered { background: #e7eefb; color: #24478f; }
.tag.uncertain { background: #fff0cc; color: #7a5600; }
.tag.low { background: #fde8e4; color: #8f2a17; }
.tag.okk { background: #e6f2ea; color: #23633a; }
.muted { color: #5b6476; }
.lvl2 { padding-left: 5mm; }
.lvl3 { padding-left: 10mm; }
.small { font-size: 8.5pt; }
.pb { break-before: page; }
"""


def _e(x: Any) -> str:
    return escape(str(x))


def _decisions(a: dict[str, Any]) -> list[str]:
    p, c = a["prepare"], a["counts"]
    out = []
    n_unc = len(a["structure"]["uncertain"])
    if n_unc:
        out.append(
            f"<b>{n_unc} lines</b> could be headings or normal text — the tool chose the most "
            "likely kind for each (see <i>Decisions the tool made</i> at the top). A wrong pick "
            "can be overridden; the next run keeps the correction."
        )
    third = [h for h in a["structure"]["headings"] if re.match(r"^\d+\.\d+\.\d+", h["text"])]
    if third:
        out.append(
            f"<b>{len(third)} headings use a third numbering level</b> (e.g. "
            f"“{_e(third[0]['text'][:40])}…”). The specs name chapters (1) and subchapters "
            "(1.1) only — how should these look, and do they go in the table of contents?"
        )
    t_fig = p.get("tables_captioned_as_figures", 0)
    if c["tables"] and (p["tables_without_caption"] or t_fig):
        bits = []
        if t_fig:
            verb = "carries" if t_fig == 1 else "carry"
            bits.append(
                f"{t_fig} {verb} a figure caption (“Abbildung …”), so they count as figures"
            )
        if p["tables_without_caption"]:
            n = p["tables_without_caption"]
            bits.append(f"{n} {'has' if n == 1 else 'have'} no title")
        ref = p.get("reference_tables", 0)
        tail = f"; {ref} more are lists like the glossary, which need no title" if ref else ""
        out.append(
            f"<b>Tables:</b> of {c['tables']} tables, " + " and ".join(bits) + tail + ". So the "
            "list of tables would stay empty — keep these as figures, or add table titles to the "
            "manuscript? The brief allows no new caption text."
        )
    nonum = p.get("captions_without_number", [])
    if nonum:
        out.append(
            f"<b>{len(nonum)} caption{'s' if len(nonum) > 1 else ''} without a number</b> "
            f"(“{_e(nonum[0])}”). A number would add text — number it, or leave it out of "
            "the list of figures?"
        )
    if p["figures_without_caption"]:
        out.append(
            (
                "<b>1 image has no caption</b>, so it won't"
                if len(p["figures_without_caption"]) == 1
                else f"<b>{len(p['figures_without_caption'])} images have no caption</b>, "
                "so they won't"
            )
            + " be numbered or appear in the list of figures. See <i>Images</i>."
        )
    low = [i for i in a["images"] if i["status"] == "low"]
    if low:
        out.append(
            f"<b>{len(low)} image{'s are' if len(low) != 1 else ' is'} below "
            f"{a['min_image_dpi']} dpi</b> at their print size — "
            "better files are needed for sharp print. See <i>Images</i>."
        )
    return out


def _content_changes(a: dict[str, Any]) -> str:
    """The one kind of text change the tool makes — its own box at the top of
    page 1 (2026-11-30, Marijke): trailing colons removed from headings."""
    colons = [h["text"] for h in a["structure"]["headings"] if h["text"].rstrip().endswith(":")]
    if not colons:
        return ""
    items = "".join(f"<li>“{_e(t)}” → “{_e(t.rstrip().rstrip(':'))}”</li>" for t in colons)
    return (
        f"<div class='box decide'><h3>Content changes — {len(colons)} "
        f"heading{'s' if len(colons) != 1 else ''}</h3>"
        "<p class='small'>The only text the tool changes: a trailing colon on a chapter or "
        "subheading is removed, in the book and in its table of contents (0.21).</p>"
        f"<ul>{items}</ul></div>"
    )


def _tool_choices(a: dict[str, Any]) -> str:
    """The lines the tool was not sure about, with the pick it made — first
    thing in the report, so a wrong pick is caught early."""
    unc = a["structure"]["uncertain"]
    if not unc:
        return ""
    rows = "".join(
        f"<tr><td class='num'>{n + 1}</td><td>{_e(h['text'])}</td>"
        f"<td><b>{KIND_NAME[h['kind']]}</b></td><td class='small'>{_e(h['reason'])}</td></tr>"
        for n, h in enumerate(unc)
    )
    return (
        f"<div class='box decide'><h3>Decisions the tool made — {len(unc)} "
        f"line{'s' if len(unc) != 1 else ''}</h3>"
        "<p class='small'>These lines could be headings or normal text; the tool chose the most "
        "likely kind and formatted the book with it. Please check them — a wrong pick can be "
        "corrected, and the next run keeps the correction.</p>"
        "<table><tr><th class='num'>#</th><th>Line</th><th>Chosen</th><th>Why it was unsure</th>"
        f"</tr>{rows}</table></div>"
    )


def _overview(a: dict[str, Any]) -> str:
    c, pg = a["counts"], a["pages"]
    m = pg["kdp_inside_margin"]
    decisions = _decisions(a)
    info = []
    t = a["typed_toc"]
    if t.get("present"):
        diff = len(t["wording_differs"]) + len(t["no_heading_found"]) + len(t["heading_not_listed"])
        info.append(
            f"The typed table of contents differs from the headings in {diff} places; "
            "the automatic table of contents replaces it (agreed, Q6). See "
            "<i>Typed table of contents</i>."
        )
    other = a["prepare"]["language_tags"]["other"]
    if other:
        tags = ", ".join(f"{_e(k)} × {v}" for k, v in other.items())
        info.append(
            f"Some text is tagged with another language ({tags}); it will be set to the "
            "book's language, so hyphenation works."
        )
    if a["prepare"]["empty_paragraphs"]:
        info.append(
            f"{a['prepare']['empty_paragraphs']} empty paragraphs are used as spacing; "
            "the styles take over their job (the title page keeps its own layout)."
        )
    stats = [
        (f"{c['words']:,}".replace(",", "."), "words"),
        (c["chapters"], "chapters"),
        (c["subchapters"], "numbered subchapters"),
        (c["subheadings"], "subheadings"),
        (c["images"], "images"),
        (c["tables"], "tables"),
        (c["footnotes"], "footnotes"),
        (f"{pg['low']}–{pg['high']}", "estimated pages (print)"),
    ]
    grid = "".join(f'<div class="stat"><b>{_e(v)}</b><span>{_e(k)}</span></div>' for v, k in stats)
    dec = (
        ("<ul>" + "".join(f"<li>{d}</li>" for d in decisions) + "</ul>")
        if decisions
        else "<p>Nothing — the structure is clear.</p>"
    )
    margin = (
        f"KDP's minimum inside margin for up to {m['pages']} pages is {m['minimum_cm']} cm; "
        f"the book uses {m['inside_cm']} cm — " + ("fine." if m["ok"] else "<b>too small</b>.")
    )
    return f"""
<div class="box"><h3>What was done</h3>
<p>The manuscript <b>{_e(a["manuscript"]["file"])}</b> was analysed. Nothing has been formatted
yet (to-do 1: “Nog niets opmaken”). The text is not judged in any way — only its technical
structure and formatting (brief §2).</p></div>
<div class="box decide"><h3>What needs a decision</h3>{dec}</div>
<div class="grid">{grid}</div>
<div class="box"><h3>Good to know</h3><ul>{"".join(f"<li>{i}</li>" for i in info)}
<li>{margin}</li></ul></div>
<div class="box"><h3>Files</h3><ul><li>This report (PDF).</li>
<li><span class="muted">analysis.json — the same findings for the tool's next steps.</span></li></ul>
<p class="small muted">Checks on the formatted files start with the structure preview; this round
formats nothing, so there is nothing to compare yet.</p></div>
"""


def _headings(a: dict[str, Any]) -> str:
    unc = a["structure"]["uncertain"]
    q = ""
    if unc:
        q = (
            f"<p class='small'>{len(unc)} line{'s were' if len(unc) != 1 else ' was'} not decided "
            "by a rule; the tool chose the most likely kind — see <i>Decisions the tool made</i> "
            "on page 1.</p>"
        )
    rows = "".join(
        f"<tr><td class='lvl{h['level']}'>{_e(h['text'])}</td><td>{KIND_NAME[h['kind']]}</td>"
        f"<td class='num'>{h['size']:g} pt</td>"
        f"<td><span class='tag {h['how']}'>{HOW_NAME[h['how']]}</span></td></tr>"
        for h in a["structure"]["headings"]
    )
    c = a["counts"]
    return f"""
<h2 class="pb">Headings</h2>
<p>The manuscript has no Word heading styles; sizes and bold were set by hand. The tool
recognised the structure by rules (relative to the body text, {a["structure"]["body_size"]:g} pt):
{c["chapters"]} chapters, {c["parts"]} parts at chapter level, {c["subchapters"]} numbered
subchapters and {c["subheadings"]} subheadings. Every heading shows how it was decided.</p>
{q}
<h3>All headings</h3>
<table><tr><th>Heading</th><th>Kind</th><th class="num">Size now</th><th>Decided</th></tr>{rows}</table>
"""


def _toc(a: dict[str, Any]) -> str:
    t = a["typed_toc"]
    if not t.get("present"):
        return "<h2>Typed table of contents</h2><p>None found.</p>"

    def lst(items: list[Any], fmt: Any) -> str:
        return (
            "<ul>" + "".join(f"<li>{fmt(i)}</li>" for i in items) + "</ul>"
            if items
            else "<p class='muted'>None.</p>"
        )

    return f"""
<h2>Typed table of contents</h2>
<p>The manuscript has a typed table of contents with {t["entries"]} entries. Compared with the
headings, character for character: {t["same"]} are the same; the order is
{"the same" if t["order_ok"] else "<b>different</b>"}. It is replaced by the automatic table of
contents (agreed, Q6); the differences show where the typed list was out of date.</p>
<h3>Worded differently ({len(t["wording_differs"])})</h3>
{lst(t["wording_differs"], lambda d: f"typed: “{_e(d['typed'])}”<br><span class='muted'>heading: “{_e(d['heading'])}”</span>")}
<h3>In the typed list, but no such heading ({len(t["no_heading_found"])})</h3>
{lst(t["no_heading_found"], lambda x: f"“{_e(x)}”")}
<h3>Heading not in the typed list ({len(t["heading_not_listed"])})</h3>
{lst(t["heading_not_listed"], lambda x: f"“{_e(x)}”")}
"""


def _images(a: dict[str, Any]) -> str:
    rows = []
    for i in a["images"]:
        tag = {"ok": "okk", "low": "low"}.get(i["status"], "rule")
        rows.append(
            f"<tr><td class='num'>{i['n']}</td><td>{_e(i['caption'] or '— no caption')}</td>"
            f"<td class='small'>{_e(i['where'])}</td><td>{_e(i['format'])}</td>"
            f"<td class='num'>{'×'.join(map(str, i['px'])) if i['px'] else '—'}</td>"
            f"<td class='num'>{i['placed_cm'][0]:.1f} → {i['final_cm'][0]:.1f} cm</td>"
            f"<td><span class='tag {tag}'>{_e(i['dpi'] or '—')} dpi</span></td>"
            f"<td class='small'>{_e(i['advice'])}</td></tr>"
        )
    wide = sum(1 for i in a["images"] if i["wider_than_text"])
    return f"""
<h2 class="pb">Images</h2>
<p>{len(a["images"])} images. Resolution is measured at the size the image gets in the book
(at most the text width). Below 300 dpi print can look soft. {wide} images are wider than the
text area and are scaled down in proportion — never stretched or enlarged.</p>
<div class="box"><h3>For every new image file</h3><ul>
<li>Charts and diagrams: a vector file (PDF, SVG or EMF) stays sharp at any size; otherwise PNG
at the pixel width named in the table.</li>
<li>Photos: JPEG at high quality.</li>
<li>Text inside charts in Source Sans Pro, so it matches the book.</li>
<li>Same content as now — a new file only replaces the picture, never changes its caption or
number.</li></ul></div>
<table><tr><th class="num">#</th><th>Caption</th><th>Where</th><th>Format</th><th class="num">Pixels</th>
<th class="num">Width now → in book</th><th>Resolution</th><th>Advice</th></tr>{"".join(rows)}</table>
"""


def _table_title(t: dict[str, Any]) -> str:
    if t.get("reference_list"):
        return "— a list (no title needed)"
    if not t["caption"]:
        return "— no title"
    return f"{t['caption']} (a figure caption)" if t.get("caption_is_figure") else t["caption"]


def _tables(a: dict[str, Any]) -> str:
    rows = "".join(
        f"<tr><td class='num'>{t['n']}</td><td>{_e(_table_title(t))}</td>"
        f"<td class='small'>{_e(t['where'])}</td><td class='num'>{t['rows']} × {t['cols']}</td>"
        f"<td class='num'>{_e(t['width_cm'] or '—')} cm</td>"
        f"<td>{'yes' if t['merged_cells'] else 'no'}</td></tr>"
        for t in a["tables"]
    )
    return f"""
<h2>Tables</h2>
<p>All tables stay editable Word tables; they get the agreed table style (all lines, bold
header row, 9 pt).</p>
<table><tr><th class="num">#</th><th>Title</th><th>Where</th><th class="num">Rows × columns</th>
<th class="num">Width</th><th>Merged cells</th></tr>{rows}</table>
"""


def _prepare(a: dict[str, Any]) -> str:
    p = a["prepare"]
    objs = ", ".join(f"{k}: {v}" for k, v in p["objects"].items()) or "none"
    lb = p["line_breaks"]
    where = "".join(f"<li class='small'>{_e(w)}</li>" for w in lb["where"])
    items = [
        f"<b>{p['empty_paragraphs']}</b> empty paragraphs used as spacing — removed, except on "
        "the title page, which keeps its own layout; elsewhere the styles' spacing takes over.",
        f"<b>{lb['count']}</b> manual line breaks in {lb['paragraphs']} paragraphs — kept in print"
        " (they can be deliberate); turned into paragraph breaks in the e-book.",
        f"<b>{p['page_breaks']}</b> manual page breaks — replaced by the agreed rule (each chapter on a new page).",
        f"Language tags: {_e(p['language_tags']['all'] or 'none')} — the book's language is "
        f"{_e(p['language_tags']['book'])}.",
        f"Hidden text: {p['hidden_characters']} characters · tracked changes: {p['tracked_changes']}"
        f" · comments: {p['comments']}.",
        f"Other objects: {_e(objs)} — kept as they are.",
        f"Images floating in the text: {p['floating_images']} · only linked, not stored: {p['linked_images']}.",
    ]
    return f"""
<h2 class="pb">What to prepare first</h2>
<ul>{"".join(f"<li>{i}</li>" for i in items)}</ul>
<h3>Where the manual line breaks are (first {len(lb["where"])})</h3><ul>{where}</ul>
"""


def _inconsistencies(a: dict[str, Any]) -> str:
    blocks = []
    for item in a["inconsistencies"]:
        vs = item["variants"]

        def look(v: dict[str, Any]) -> str:
            lk = v["look"]
            bits = [f"{lk['size']:g} pt" if lk.get("size") else ""]
            if lk.get("bold") is not None:
                bits.append("bold" if lk["bold"] else "not bold")
            if lk.get("italic"):
                bits.append("italic")
            if lk.get("font"):
                bits.append(str(lk["font"]))
            if lk.get("align"):
                bits.append(f"aligned {lk['align']}")
            return ", ".join(b for b in bits if b)

        rows = "".join(
            f"<tr><td>{_e(look(v))}</td><td class='num'>{v['count']}</td><td class='small'>"
            + ("<i>most common</i>" if n == 0 else "<br>".join(_e(w) for w in v["where"][:4]))
            + "</td></tr>"
            for n, v in enumerate(vs[:8])
        )
        more = (
            f"<p class='small muted'>… and {len(vs) - 8} more variations.</p>"
            if len(vs) > 8
            else ""
        )
        flag = (
            "<p class='small'><span class='tag uncertain'>bold/italic differ</span> bold and "
            "italic are protected — these are not changed without your answer.</p>"
            if item["emphasis_differs"]
            else ""
        )
        blocks.append(
            f"<h3>{_e(item['element'])}</h3>{flag}<table><tr><th>Looks like</th>"
            f"<th class='num'>Count</th><th>Where</th></tr>{rows}</table>{more}"
        )
    return f"""
<h2 class="pb">Formatting inconsistencies</h2>
<p>Elements of the same kind that look different now. This is about formatting only — the
styles make them uniform. Differences in the text itself are never reported (brief §2).</p>
{"".join(blocks) or "<p>None.</p>"}
"""


def _rest(a: dict[str, Any]) -> str:
    pg, g = a["pages"], a["glyphs"]
    fonts = ", ".join(
        f"{_e(k)} ({v:,} characters)".replace(",", ".")
        for k, v in list(a["fonts_used"].items())[:6]
    )
    if g.get("run"):
        miss = g["missing"]
        glyph = (
            "Every character in the text exists in the font."
            if not miss
            else "Missing in the font: "
            + "; ".join(f"{k}: {', '.join(v)}" for k, v in miss.items())
        )
        if g.get("symbol_characters"):
            glyph += (
                f" Symbol characters ({', '.join(g['symbol_characters'])}) keep their own "
                "symbol font."
            )
    else:
        glyph = f"Not run: {_e(g.get('why'))}."
    body = a["proposals"]["body"]
    variants = ", ".join(f"{s:g} pt / {line:g} pt" for s, line in a["proposals"]["body_variants"])
    return f"""
<h2>Fonts and characters</h2>
<p>Fonts used now: {fonts}. Everything becomes Source Sans Pro; equations and symbol
characters keep their own font.</p><p>{glyph}</p>
<h2>Page count</h2>
<p>Estimated {pg["pages"]} pages per print version (range {pg["low"]}–{pg["high"]}), with about
{pg["chars_per_line"]} characters per line and {pg["lines_per_page"]} lines per page. This is a
model, not a rendering: the exact count comes with the structure preview.</p>
<h2>Body text</h2>
<p>Proposal: {body["size_pt"]:g} pt, exactly {body["line_pt"]:g} pt from line to line,
{_e(body["align"])}, automatic hyphenation in the book's language. The sample pages show three
versions side by side: {variants}.</p>
<h2>Settings and tool version</h2>
<table>
<tr><th>Tool</th><td>{_e(a["tool"]["name"])} {_e(a["tool"]["version"])}, {_e(a["tool"]["date"])}</td></tr>
<tr><th>Profile</th><td>{_e(a["layout"]["profile"])}, language {_e(a["layout"]["language"])}</td></tr>
<tr><th>Manuscript</th><td>{_e(a["manuscript"]["file"])}<br><span class="small muted">SHA-256
{_e(a["manuscript"]["sha256"])} — unchanged after this run</span></td></tr>
</table>
"""


def render_html(a: dict[str, Any], round_name: str) -> str:
    title = (
        a["structure"]["title_lines"][0]
        if a["structure"]["title_lines"]
        else a["manuscript"]["file"]
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Layout analysis — {_e(title)}</title><style>{CSS}</style></head><body>
<h1>Layout analysis</h1>
<p class="sub">{_e(title)} · {_e(round_name)} · {_e(a["tool"]["date"][:10])}</p>
{_content_changes(a)}{_tool_choices(a)}{_overview(a)}{_headings(a)}{_toc(a)}{_images(a)}{_tables(a)}{_prepare(a)}{_inconsistencies(a)}{_rest(a)}
</body></html>"""


def write_pdf(html: str, output_path: Path) -> None:
    """Print the HTML to an A4 PDF with Chromium, page numbers in the footer."""
    from playwright.sync_api import sync_playwright

    footer = (
        "<div style='font-size:8px;width:100%;text-align:center;color:#5b6476'>"
        "<span class='pageNumber'></span> / <span class='totalPages'></span></div>"
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_content(html, wait_until="load")
        page.pdf(
            path=str(output_path),
            format="A4",
            print_background=True,
            display_header_footer=True,
            header_template="<div></div>",
            footer_template=footer,
            margin={"top": "18mm", "bottom": "18mm", "left": "16mm", "right": "16mm"},
        )
        browser.close()


STATUS_TAG = {"passed": "okk", "failed": "low", "not run": "uncertain"}


def _checks_section(name: str, results: list[Any], first: bool) -> str:
    order = {"failed": 0, "not run": 1, "passed": 2}
    rows = "".join(
        f"<tr><td class='num'>{_e(r.id)}</td><td>{_e(r.title)}{' <b>[gate]</b>' if r.gate else ''}</td>"
        f"<td><span class='tag {STATUS_TAG.get(r.status, 'rule')}'>{_e(r.status)}</span></td>"
        f"<td class='small'>{_e(r.detail)}"
        + ("<br>" + "<br>".join(_e(i) for i in r.items[:4]) if r.items else "")
        + "</td></tr>"
        for r in sorted(
            results, key=lambda r: (order.get(r.status, 3), tuple(int(x) for x in r.id.split(".")))
        )
    )
    intro = (
        """<p>Every check of the check list (PRD Appendix A), on each file, against the
original. <b>[gate]</b> checks are about the content: if one fails, nothing goes out.
“Not run” always says why — a check is never reported as passed unless it ran.</p>"""
        if first
        else ""
    )
    return f"""
<h2 class="pb">Checks — {_e(name)}</h2>{intro}
<table><tr><th class="num">#</th><th>Check</th><th>Result</th><th>Details</th></tr>{rows}</table>
"""


def _outcome_table(sets: list[tuple[str, list[Any]]]) -> str:
    """Page 1: per file, what is good and what is not — at a glance."""
    rows = ""
    for name, rs in sets:
        failed = [r for r in rs if r.status == "failed"]
        n_pass = sum(1 for r in rs if r.status == "passed")
        n_nr = sum(1 for r in rs if r.status == "not run")
        tag = (
            "<span class='tag okk'>good</span>"
            if not failed
            else f"<span class='tag low'>{len(failed)} to look at</span>"
        )
        what = (
            "<br>".join(f"{_e(r.id)} {_e(r.title)}: {_e(r.detail)}" for r in failed)
            or "everything that ran passed"
        )
        rows += (
            f"<tr><td><b>{_e(name)}</b></td><td>{tag}</td><td class='num'>{n_pass}</td>"
            f"<td class='num'>{len(failed)}</td><td class='num'>{n_nr}</td>"
            f"<td class='small'>{what}</td></tr>"
        )
    return f"""
<h3>Outcome per file</h3>
<table><tr><th>File</th><th>Result</th><th class="num">Passed</th><th class="num">Failed</th>
<th class="num">Not run</th><th>What to look at</th></tr>{rows}</table>
"""


def _bad_images(a: dict[str, Any]) -> str:
    bad = [i for i in a["images"] if i["status"] == "low" or not i["caption"]]
    if not bad:
        return ""
    rows = "".join(
        f"<tr><td class='num'>{i['n']}</td><td>{_e(i['caption'] or '— no caption')}</td>"
        f"<td class='small'>{_e(i['where'])}</td>"
        f"<td><span class='tag {'low' if i['status'] == 'low' else 'uncertain'}'>"
        f"{_e(i['dpi'] or '—')} dpi</span></td><td class='small'>{_e(i['advice'])}</td></tr>"
        for i in bad
    )
    return f"""
<h3>Images to look at — {len(bad)}</h3>
<p class="small">Below {a["min_image_dpi"]} dpi at print size, or without a caption (an image
without a caption gets no number and is not in the list of figures). The full image table is
in the appendix.</p>
<table><tr><th class="num">#</th><th>Caption</th><th>Where</th><th>Resolution</th><th>Advice</th>
</tr>{rows}</table>
"""


def _findings_detail(a: dict[str, Any], sets: list[tuple[str, list[Any]]], notes: list[str]) -> str:
    """Own page: every item behind the counts on page 1, nothing summarised."""
    parts = [
        "<h2 class='pb'>The findings in detail</h2>",
        "<p>Each finding from the overview, item by item.</p>",
        _tool_choices(a),
        _bad_images(a),
    ]
    groups: dict[tuple[str, str, str, tuple[str, ...]], list[str]] = {}
    for name, rs in sets:
        for r in rs:
            if r.status == "failed":
                groups.setdefault((r.id, r.title, r.detail, tuple(r.items)), []).append(name)
    for (rid, rtitle, detail, items), names in groups.items():
        lis = "".join(f"<li class='small'>{_e(i)}</li>" for i in items)
        parts.append(
            f"<h3>{_e(rid)} {_e(rtitle)} — {_e(', '.join(names))}</h3>"
            f"<p>{_e(detail)}</p>" + (f"<ul>{lis}</ul>" if lis else "")
        )
    if notes:
        parts.append("<h3>Notes</h3><ul>" + "".join(f"<li>{_e(n)}</li>" for n in notes) + "</ul>")
    return "".join(parts)


def _changes_section(changes: list[tuple[str, str, int]]) -> str:
    if not changes:
        return ""
    rows = "".join(
        f"<tr><td class='num'>{_e(i)}</td><td>{_e(t)}</td><td class='num'>{_e(n)}</td></tr>"
        for i, t, n in changes
    )
    return f"""
<h2 class="pb">What the tool changed</h2>
<p>Only the changes the check list allows (PRD Appendix A, section 0). Everything else is
exactly the original — the checks below prove it.</p>
<table><tr><th class="num">#</th><th>Change</th><th class="num">Count</th></tr>{rows}</table>
"""


def _hyphens_section(hyphens: list[tuple[int, str]] | None) -> str:
    if hyphens is None:
        return "<h2>Word breaks</h2><p>Not run: no print rendering in this round.</p>"
    if not hyphens:
        return "<h2>Word breaks</h2><p>No word is broken at a line end in the print rendering.</p>"
    rows = "".join(f"<tr><td class='num'>{p}</td><td>{_e(w)}</td></tr>" for p, w in hyphens)
    return f"""
<h2>Word breaks</h2>
<p>{len(hyphens)} words are broken at a line end in the print rendering (automatic
hyphenation in the book's language). Every break is listed so each one can be read
back; a bad break can be fixed with a no-break hyphen in the manuscript.</p>
<table><tr><th class="num">Page</th><th>Word</th></tr>{rows}</table>
"""


# Tests on the overview page group by the promise they guard (2026-12-02,
# Marijke). A finding appears in exactly one place, decided by who acts on it:
# manuscript-side findings become recommendations; Tests holds only the tool's
# own guarantees, so red there really means "do not deliver".
TEST_GROUPS: list[tuple[str, set[str], str]] = [
    (
        "The text is untouched",
        {"1", "2", "9", "10"},
        "word for word, character for character — nothing lost, added or restyled",
    ),
    (
        "The structure is right",
        {"3", "4", "7"},
        "headings, contents lists and captions match the manuscript",
    ),
    (
        "The layout is consistent",
        {"5", "8", "11", "13", "15"},
        "the same rules everywhere: lists, tables, spacing, quotes, e-book hygiene",
    ),
    ("The images", {"6"}, "every image placed, undistorted and complete"),
    (
        "The result is stable",
        {"12", "14", "16"},
        "the delivery is complete and a re-run gives exactly the same book",
    ),
]

# findings the manuscript's author acts on: a short label and the advice
MANUSCRIPT_CHECKS = {
    "6.6": "Supply higher-resolution originals; these images fall below 300 dpi at print size.",
    "7.1": "Add the missing caption; an uncaptioned image receives no number and is "
    "absent from the list of figures.",
    "13.6": "Review the heading hierarchy; one level is skipped.",
    "10.2": "Verify or remove the link that does not respond.",
}
MANUSCRIPT_LABELS = {
    "6.6": "Image resolution",
    "7.1": "Missing image caption",
    "13.6": "Heading hierarchy",
    "10.2": "External link",
}


def tests_overview(results: list[Any]) -> list[dict[str, Any]]:
    """The Tests block: per promise group, how many of the tool's own checks
    ran and passed, with anything failed spelled out."""
    out = []
    for name, sections, sentence in TEST_GROUPS:
        ran = [
            r
            for r in results
            if r.id.split(".")[0] in sections
            and r.status != "not run"
            and r.id not in MANUSCRIPT_CHECKS
        ]
        failed = [r for r in ran if r.status == "failed"]
        out.append(
            {
                "name": name,
                "sentence": sentence,
                "passed": len(ran) - len(failed),
                "total": len(ran),
                "failed": [{"id": r.id, "title": r.title, "detail": r.detail} for r in failed],
            }
        )
    return out


def recommendations(a: dict[str, Any], results: list[Any]) -> list[dict[str, Any]]:
    """Manuscript-side findings as advice: failed manuscript checks, plus the
    analysis's low-resolution images when the print check did not run."""
    out = []
    seen_dpi = False
    caption_items: list[str] = []
    for r in results:
        if r.status == "failed" and r.id in MANUSCRIPT_CHECKS:
            seen_dpi = seen_dpi or r.id == "6.6"
            if r.id == "7.1":
                # merged below with uncaptioned tables: one numbering series
                caption_items += list(r.items)[:8] or ([r.detail] if r.detail else [])
                continue
            out.append(
                {
                    "what": MANUSCRIPT_LABELS[r.id],
                    "advice": MANUSCRIPT_CHECKS[r.id],
                    "items": list(r.items)[:8] or ([r.detail] if r.detail else []),
                }
            )
    if not seen_dpi:
        low = [i for i in a.get("images", []) if i.get("status") == "low"]
        if low:
            out.append(
                {
                    "what": "Image resolution",
                    "advice": (
                        f"{len(low)} images fall below {a.get('min_image_dpi', 300)} dpi "
                        "at print size. Acceptable on e-readers; supply sharper "
                        "originals before a print edition."
                    ),
                    "items": [
                        f"image {i['n']}: {i['caption'] or 'no caption'} ({i['dpi']} dpi)"
                        for i in low[:8]
                    ],
                }
            )
    bare = [t for t in a.get("tables", []) if not t.get("caption") and not t.get("reference_list")]
    caption_items += [
        f"table {t['n']} ({t['rows']} × {t['cols']}) — {t.get('where', '')}" for t in bare[:8]
    ]
    if caption_items:
        # images and tables share one numbering series in this book, so a
        # missing caption is one recommendation, whatever it hangs under
        out.append(
            {
                "what": "Missing captions",
                "advice": "Add a caption; an image or table without one receives no "
                "number in the series and is absent from the lists at the back.",
                "items": caption_items[:8],
            }
        )
    return out


def _recommendations_box(recs: list[dict[str, Any]]) -> str:
    if not recs:
        return (
            "<div class='box ok'><h2>Recommendations</h2>"
            "<p>None — the manuscript needs no changes for this e-book.</p></div>"
        )
    parts = []
    for rec in recs:
        lis = "".join(f"<li class='small'>{_e(i)}</li>" for i in rec["items"])
        parts.append(
            f"<h3>{_e(rec['what'])}</h3><p>{_e(rec['advice'])}</p>"
            + (f"<ul>{lis}</ul>" if lis else "")
        )
    return "<div class='box decide'><h2>Recommendations</h2>" + "".join(parts) + "</div>"


def content_highlights(
    changes: list[tuple[str, str, int]],
    colon_headings: list[str],
    list_titles: list[str],
) -> list[dict[str, Any]]:
    """The content changes worth the overview (2026-12-02, Marijke): the
    generated pieces, the replaced typed contents and the removed trailing
    colons — each with the lines behind it where they exist."""
    items_by_id = {
        "0.8": ["Table of contents", *list_titles],
        "0.21": sorted(colon_headings),
    }
    keep = ("0.8", "0.11", "0.21")
    return [
        {"text": t, "count": n, "items": items_by_id.get(i, [])} for i, t, n in changes if i in keep
    ]


def _highlights_box(cc: list[dict[str, Any]]) -> str:
    if not cc:
        return (
            "<div class='box ok'><h2>Content changes</h2><p>None — the text is untouched.</p></div>"
        )
    rows = ""
    for c in cc:
        lis = "".join(f"<li class='small'>{_e(i)}</li>" for i in c["items"])
        body = f"<p>{_e(c['text'])} — <b>{c['count']}</b></p>"
        if lis:
            body = f"<p>{_e(c['text'])} — <b>{c['count']}</b></p><ul>{lis}</ul>"
        rows += body
    return "<div class='box'><h2>Content changes</h2>" + rows + "</div>"


def _tests_box(groups: list[dict[str, Any]]) -> str:
    rows = ""
    for g in groups:
        ok = not g["failed"]
        tag = (
            f"<span class='tag okk'>{g['passed']} of {g['total']}</span>"
            if ok
            else f"<span class='tag low'>{g['passed']} of {g['total']}</span>"
        )
        extra = "".join(
            f"<br><span class='small'>✗ {_e(f['id'])} {_e(f['title'])}: {_e(f['detail'])}</span>"
            for f in g["failed"]
        )
        rows += (
            f"<tr><td><b>{_e(g['name'])}</b><br><span class='small muted'>"
            f"{_e(g['sentence'])}</span>{extra}</td><td>{tag}</td></tr>"
        )
    return (
        "<div class='box'><h2>Tests</h2>"
        "<p>The tool's own guarantees, grouped by what they protect. Every single check "
        "is in the appendix; a red group means: do not deliver.</p>"
        f"<table>{rows}</table></div>"
    )


def render_delivery_html(
    a: dict[str, Any],
    sets: list[tuple[str, list[Any]]],
    files: list[tuple[str, str]],
    round_name: str,
    title_line: str,
    what: str,
    notes: list[str],
    pages: int | None,
    changes: list[tuple[str, str, int]] | None = None,
    hyphens: list[tuple[int, str]] | None = None,
    highlights: list[dict[str, Any]] | None = None,
) -> str:
    results = [r for _, rs in sets for r in rs]
    gate = [r for r in results if r.gate and r.status != "passed"]
    ready = not gate
    gate_box = (
        "<div class='box ok'><h3>Ready to send</h3><p>Every content check passed: the text, "
        "numbers, emphasis, images, tables and notes are exactly the original's.</p></div>"
        if ready
        else "<div class='box decide'><h3>Not ready — do not send</h3><p>These content checks did not "
        "pass, so nothing goes out until they are fixed:</p><ul>"
        + "".join(
            f"<li>{_e(name)}: {_e(r.id)} {_e(r.title)}: {_e(r.status)} — {_e(r.detail)}</li>"
            for name, rs in sets
            for r in rs
            if r.gate and r.status != "passed"
        )
        + "</ul></div>"
    )
    recs = recommendations(a, results)
    groups = tests_overview(results)
    file_rows = "".join(f"<li><b>{_e(n)}</b> — {_e(d)}</li>" for n, d in files)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>{_e(what)} — {_e(title_line)}</title><style>{CSS}
h1.big {{ font-size: 2.6em; margin-bottom: 0.1em; }}</style></head><body>
<h1 class="big">Overview</h1>
<p class="sub">{_e(what)} · {_e(title_line)} · {_e(round_name)} · {_e(a["tool"]["date"][:10])}</p>
{gate_box}
{_highlights_box(highlights or [])}
{_recommendations_box(recs)}
{_tests_box(groups)}
<div class="box"><h3>Files that go out</h3><ul>{file_rows}</ul>
<p class="small muted">The book file is an editable Word document (DOCX). Page counts come from
LibreOffice; a reader's layout depends on the device.</p></div>
{_findings_detail(a, sets, notes)}
{_changes_section(changes or [])}{"".join(_checks_section(n, rs, k == 0) for k, (n, rs) in enumerate(sets))}{_headings(a)}{_toc(a)}{_images(a)}{_tables(a)}{_prepare(a)}{_inconsistencies(a)}{_hyphens_section(hyphens)}{_rest(a)}
</body></html>"""
