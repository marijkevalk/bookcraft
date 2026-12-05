# PRD — book_susanne

> **Version 1.1** (2026-11-28) — formatting only. Living document: update it when scope or decisions change.
>
> Sources (both from the client, 2026-11-27):
> - [docs/client-specs.md](docs/client-specs.md) — his own specs and to-do list (chat);
> - [docs/brief-formatting-only.md](docs/brief-formatting-only.md) — his corrected brief ("NUR FORMATIERUNG"). AI-written: binding where it is about formatting and integrity, read critically elsewhere.
>
> Appendix A: the full check list.

## Overview / problem

Non-fiction manuscripts arrive as one Word file with manual formatting: no
real heading styles, sizes and bold set by hand, empty paragraphs as spacing,
plus images, charts (as pictures), tables and footnotes. The client needs each
book laid out to fixed specs for three KDP outputs — Kindle e-book, paperback
and hardcover — with an automatic table of contents, numbered figures with a
list of figures, and a list of tables. Doing that by hand for every book is
slow and error-prone.

`book_susanne` does the layout with rules, driven by a settings file per book.
It runs on Marijke's server; people use it through a web page.
The first book is a German non-fiction manuscript that is still a working
version; the next book must work without code changes.

## Goals

- **Reusable** — works for any non-fiction manuscript; anything book-specific lives in per-book input, not in the code.
- **Self-service** — people run it themselves through a web page on Marijke's server (`kdp-formatter.marijkevalk.nl`, with its own password); nothing to install, no help from us needed for a normal book. The web page is built last (F12); until then Marijke runs the tool.
- **Formatting only** — the tool lays out the book and never checks, judges or reports on the content (brief §2: "UITSLUITEND OPMAAK. GEEN INHOUDELIJKE CONTROLE OF BEWERKING").
- **No AI** — fully rule-based and deterministic; where something is unclear the tool asks the user. Needs no AI account; the manuscript never leaves the server.
- **Lossless** — every word, number, image, table and footnote in the output is the same as in the original.
- **Honest checks** — the tool reports what it checked, what passed, what failed and what it could not check.

## Non-goals

- Editing the content: no rewriting, shortening, adding or removing text.
- Any content check: no fact-checking, proofreading, spelling or grammar checks. Obvious errors, repetitions and inconsistencies in the *content* are left as they are and not reported (brief §2). Inconsistencies in the *formatting* are reported — that is formatting, not content (F3).
- New emphasis: no bold or italic added because something seems important (brief §2, §5).
- New alt text: existing alt text is kept, none is added (brief §7).
- Inventing missing data (ISBN, copyright, captions).
- Fiction / romance books — that is `romans/`.
- Replacing Word: the outputs are normal, editable DOCX files that people keep adjusting in Word.

## Target users

- **The client and whoever prepares his books** — in their browser, through the web page on Marijke's server; not necessarily technical.
- **Marijke** — maintains the tool and can run it for the client.

## Layout specs (client, 2026-11-27; his answers 2026-11-28)

The default profile. The values live in the book's settings, not in the code.
The Q numbers point to the client's answers below.

| Item | Value |
|---|---|
| Trim size | 15.24 × 22.86 cm (6 × 9 in) |
| Margins (mirrored) | inside 1.40 cm, outside 1.15 cm, top 1.25 cm, bottom 1.45 cm |
| Font | Source Sans Pro for every part of the book — headings, captions, footnotes, tables, table of contents, page numbers (Q16). The manuscript already uses it under exactly that name. Equations, symbols and text inside chart images stay as they are |
| Body text | chosen on the sample pages (Q14). Proposal 10.5 pt, exactly 14 pt line to line, justified, German hyphenation. The e-book is ragged right (2026-11-30, Marijke: justified lines looked stretched; e-readers justify themselves). The manuscript now: 11 pt, 16.0 pt line to line |
| Paragraph spacing | 8 pt after |
| Chapters (1, 2 … X) | 18 pt, bold, left-aligned; each starts on a new page, slightly down (0.12 page; Q1, Q2 — changed from a quarter page 2026-11-30, Marijke: too deep). Unnumbered parts at chapter level (dedication, table of contents, sources, the lists) also start on a new page |
| Numbered subchapters (1.1 …) | 14 pt, bold; no new page — 18 pt before (more than one blank line, as asked: "mind. Blank"), 8 pt after the whole heading; a two-line heading's second line aligned under the text (Q1, Q3) |
| Unnumbered subheadings and example titles | 12 pt, bold, 12 pt before, no space before the following text (Q4) |
| Examples and definitions | as now: bold title only, not numbered (Q5) |
| Important points | existing bold and italic kept exactly; no new emphasis added (brief §2, §5) |
| Table of contents | automatic; chapters and numbered subchapters; at the front after the imprint; titled "Inhaltsverzeichnis"; replaces the typed placeholder (Q6, Q7, Q8); page numbers right-aligned without dot leaders, in the lists and in the e-book too; entries wrap 0.75 cm before the number column, so text and number never touch (2026-11-30, Marijke) |
| Lists of figures and tables | automatic; at the back; "Abbildungsverzeichnis" and "Tabellenverzeichnis" (Q8) |
| Figure and table numbering | per chapter (3.1, 3.2 …), as in the manuscript (Q9) |
| Captions | "Abbildung 3.1:" bold, caption text regular, 9 pt, under the figure; source lines ("Quelle: …") 8 pt (Q10). A caption sits tight (2 pt) above its source line and keeps with it; a caption right after a table gets 6 pt above (2026-11-30) |
| Figures | centred, at most the text width, never enlarged (Q11) |
| Tables | all lines (full grid), bold header row, 9 pt, numbers right-aligned with tabular figures (Q12); cells vertically centred with a little top/bottom padding (2026-11-30, Marijke) |
| Lists | bullet "•", 0.5 cm indent; a simple list reads like lines in a paragraph (Q13 revised 2026-11-30/12-01, Marijke): intro line at line distance above the first item, items at line distance, after the last item the normal paragraph distance. A list whose items span several lines gets paragraph distance between its items instead (line distance inside an item). A line break inside an item keeps the text under its bullet, also in the e-book; indented follow-up lines (e.g. "→ …") keep the manuscript's indent, and a follow-up line the manuscript "indented" with a stray leading space gets the item's real indent |
| Footnotes | 8.5 pt (Q15) |
| Sources list (Quellenverzeichnis) | 9 pt, hanging indent (Q15) |
| Page numbers | bottom, outer corner, Arabic, counted from the title page, shown from chapter 1 on (Q17) |
| Running heads | none (Q18) |
| Front matter | title page on a right-hand page, kept exactly as the manuscript lays it out (blank lines and all — 2026-11-30, Marijke); imprint on its back in 9 pt, on one page including the Hinweis; dedication on its own page; order unchanged (Q19) |
| Paperback vs hardcover | the same interior, unless KDP needs different hardcover margins (Q20) |
| Links | default: black, no underline in print; clickable in the e-book. This manuscript's one link is removed (Q22) |

The client welcomes better proposals ("wenn es anders sein sollte weil es
besser ist gerne Bescheid sagen"). Every deviation we propose is listed in the
report of Delivery 1 (F9).

## The element vocabulary (2026-12-01, Marijke)

A book is a **flat sequence of elements** — no containers: a chapter is its
title element, and what follows simply follows. Everything the tool does is
one of: classify a paragraph as an element, apply that element's rule, apply
its neighbour rules, and check it. Neighbour-rule provenance: **[fixed]** =
universal typography, never changes per book; **[profile]** = a value in the
profile, per flavour; **[convention]** = how this manuscript marks the
element, recalibrated per book. Anything not recognised stays exactly as the
manuscript has it, and doubt is listed with the tool's picks in the report.

| Element | Recognised by | Rule (profile key) | Neighbour rules | Checks |
|---|---|---|---|---|
| Title-page line | large lines before anything else | kept exactly as the manuscript, blank lines included | page-fill blanks above a page break removed [fixed] | 3.7 |
| Imprint line | front matter after the title page | 9 pt (`front.imprint_size_pt`) | starts page 2; holds together on one page [fixed] | 3.7 |
| Front title (dedication …) | unnumbered large bold before the contents | centred (`front.title_size_pt`, `front.title_offset_page`), own page | — | 3.7 |
| Chapter title | "N." + large + bold, or a heading style | 18 pt, new page, 0.12 down (`chapter`) | spacer carries the page break [fixed]; no blank above [fixed] | 3.1, 4.1, 12.3 |
| Part title (Danksagung, Glossar …) | unnumbered large bold after the contents | as chapter, in the contents | trailing colon removed (0.21) [fixed] | 3.1, 4.1 |
| Subchapter title | "N.N(.N)" + bold/size | 14 pt, 18 pt before (`subchapter`); number gets a tab (0.15) | the paragraph above gives up its space-after [fixed]; no blank above [fixed] | 15.11 |
| Subheading | short bold title-like line (a sentence-like line stays text — safe pick) | 12 pt, 12 pt before (`subheading`) | same as subchapter [fixed] | 15.11, picks in report |
| Body paragraph | everything else | body size/line/align (`body`; e-book ragged right) | a broken sentence rejoins at line distance [fixed] | 1.x, 2.x |
| List item | Word numbering or a List style | bullet, indent, line distance between items (`list`) | intro line at line distance above [fixed]; keeps its line breaks in the e-book [fixed] | 15.10 |
| List follow-up line ("→ …") | indented (or stray-space-"indented") line after an item | the item's text indent [fixed] | part of the list block [fixed] | 15.10 |
| Quote | italic — or plain — paragraph(s) before an attribution | body style, emphasis and colour kept | keeps line breaks in the e-book; mid-sentence splits bind [fixed] | 15.9, 2.x |
| Quote attribution | short coloured italic line (colour majority, ≤ `quote.attribution_max_chars`) [convention] | colour kept | tight under its quote, same page; no blank above [fixed] | 15.9 |
| Letter block | italic block with italic blank lines [convention] | the manuscript's exact blank-line rhythm | holds together; moves to its own page as one piece [fixed] | 11.8/13.2 exemptions |
| Figure | image paragraph | centred, at most text width, never enlarged | keeps with its caption [fixed] | 6.x |
| Caption | label + number ("Abbildung 3.1:") [convention: `labels`] | 9 pt, label bold, SEQ numbering (`caption`) | tight above its source (`caption.source_gap_pt`); 6 pt after a table (`caption.after_table_pt`) [profile] | 7.x |
| Caption source line | "Quelle: …" or smaller text under a caption [convention] | 8 pt (`caption.source_size_pt`) | belongs to the image block [fixed] | 7.x |
| Table | a Word table | 9 pt, full grid, bold header (`table`); numbers right per column (`table.numeric_column_share`) | cells vertically centred; row height from its text [fixed] | 8.x |
| Footnote | Word footnote | 8.5 pt (`footnote`) | — | 9.x |
| Sources entry | paragraph in the sources section | hanging indent (`sources`) | — | — |
| Generated: contents, lists, spacer | made by the tool | no dot leaders, page numbers, 0.75 cm gap (`toc.number_gap_cm`), hanging indent in the lists | placed after the imprint / at the back [fixed] | 4.x |

Not elements: blank lines (spacing residue — kept or removed by the rules
above) and page breaks (always a consequence of element rules). Page
furniture — margins, font, page numbers, running heads — is the profile's
general layer, not part of the sequence. Adding an element is always the same
four steps: a recognition rule, a profile rule, neighbour rules if needed,
and a check.

## Functional requirements (MVP)

Each step is a separate run; the tool never moves on to the next step by itself
(brief §1, stop rule). All book files delivered in this version are DOCX —
also intermediate versions and correction rounds; page previews are for
internal review only and never delivered (brief §1). The one exception is the
report, which is a PDF so it reads well (F9).

**F1 — Per-book project.** A book is one folder: the original manuscript
(never modified — the tool works on copies), a settings file, and numbered
output rounds (round 1, round 2, …) so earlier outputs are never overwritten.
The manuscript is still a working version, so a newer version can be dropped
in and re-run, keeping the settings and the user's answers.

**F2 — Settings, not code.** All layout values (the spec table above, plus book
language for hyphenation) live in the per-book settings. The table above is the
default profile; a client with other specs gets another profile.

**F3 — Analyse** (client to-do 1: "aangeven wat we vooraf moeten voorbereiden.
Nog niets opmaken") → the analysis findings, without formatting anything.
They go into the report of Delivery 1 (F9):
- detected structure — title, front matter, chapters, numbered subchapters, unnumbered subheadings, example titles — as an outline the user confirms or corrects, with **how sure the tool is of each heading** (by rule / answered by the user / uncertain — Appendix A, 3.1);
- inventory: existing styles and manual formatting, word count, images, charts, tables, footnotes, links, other objects (brief §3);
- what to prepare first: empty paragraphs used as spacing, manual line breaks, wrong language tags, figures or tables without a caption;
- formatting inconsistencies: elements of the same kind (headings per level, captions, body text, lists, tables, footnotes) that differ in font, size, alignment, spacing, bold or italic — each listed with its location (Appendix A, section 15);
- the typed table of contents compared with the detected headings: same titles character for character, same order, same numbering — every difference listed (Appendix A, 4.7). This also cross-checks the heading detection;
- image and chart advice (client to-do 3): resolution at print size (flag below 300 dpi), which file format to deliver each one in, and — for charts made anew — Source Sans Pro inside the chart, so it matches the text (charts are pictures; their text keeps whatever font it was made in);
- proposed body text settings and any other proposed deviations from the specs;
- estimated page count per print version, with KDP's minimum inside margin for that page count (needs page rendering — I1).

**F4 — Structure detection.** Headings are recognised from the manual
formatting (size, bold, numbering patterns) with rules, no AI. Their text is
never changed — they only get a style. Where a line is unclear, the tool picks
the most likely kind itself and lists every pick at the top of the analysis
report ("Decisions the tool made"), so nothing blocks the run (changed
2026-11-30; it used to ask first). A pick can be corrected (chapter /
subchapter / subheading / normal text — on the web page or `book-susanne
answer`); corrections are saved in the book's settings, so a re-run keeps them.

**F5 — Sample pages.** A DOCX with a few pages — body text, a chart, an image
and a table — in the agreed layout, before the whole book is formatted. The body
text is shown in variants side by side so the client can choose (Q14): the
manuscript now (11 pt / 16 pt), our proposal (10.5 pt / 14 pt), and in between
(11 pt / 15 pt).

**F6 — Format** → three separate, editable DOCX files: `Paperback_Formatted.docx`,
`Hardcover_Formatted.docx`, `Ebook_Formatted.docx` (Kindle / KDP) (brief §1).
- Print versions: the spec table, page numbers (Q17), no running heads (Q18), correct left and right pages, real Word styles for everything, headings kept with the next text, no lone lines at page breaks, table header rows repeated, tables and images inside the margins. Hardcover is its own file so it can follow KDP's hardcover rules where they differ (I2).
- Automatic table of contents with chapters and the relevant subchapters (client to-do 2; depth: Q7). All existing book parts keep their order; only the placement of the new table of contents and lists is agreed with the client (brief §8; Q8).
- Figures and charts numbered continuously with automatic number fields plus an automatic list of figures (client to-do 4); tables numbered separately plus an automatic list of tables ("Tabellen Übersicht"). Existing caption and table-title text is used literally — none is made up. A number field only replaces a typed number when it shows the same number; on any conflict (a different number, a figure without a caption) the tool stops for that item and asks (brief §2). Handwritten in-text references are never changed; technical conflicts are reported (brief §6).
- Typed bullets and numbers stay typed text and only get a style; real Word lists stay real lists — nothing is converted.
- E-book: real heading styles and lists, original reading order, clickable table of contents and lists without page numbers, no print page setup, no manual line breaks or empty paragraphs, no forced fonts that limit the reader's choice; images sized for small screens; page-number references reported (brief §6, §9).

**F7 — Swap in delivered images** (client to-do 3: "Later correct invoegen").
When the client delivers better image files, the tool puts them in at the same
place, keeping size, caption and number. — **built 2026-11-28**: `book-susanne swap-image --book DIR 3.1 FILE` (by caption number or the report's image number; `images` lists them). The file is kept read-only in the book project; every output then carries it at the same place and width (a file of another shape only with `--new-shape`: the height follows it). 6.2 proves exactly that file is in place, 6.4 that it isn't distorted, 6.6 measures the resolution of what goes out; the report lists each swap (0.10).

**F13 — Manual changes carried over** (decided 2026-11-28 — as easy and clear
for the user as possible). Every round is kept. The user may edit a delivered
file in Word and upload it again:
- every output carries an invisible tag (book, round, version), so the tool knows which delivered file it was and compares the upload with it;
- it lists every manual change, in plain words ("3 words changed on page 41", "this caption set to 10 pt");
- the changes go into the new version — in all three files, not only the one that was edited. Text changes become a new manuscript version (the original is kept); layout changes become a setting — "only here" or "for every element of this kind", the user picks;
- where a change can't be carried over automatically (for example a moved image), the tool asks;
- the report lists every manual change under its own heading, and the checks compare with the original plus exactly those changes (Appendix A, 0.13 and 16).

**Built 2026-11-28 (first version):** `book-susanne upload --book DIR EDITED.docx` reads the tag, compares with the exact file delivered, lists every change in plain words, and carries each text change it can place without guessing (the paragraph is in the manuscript once, in the same words, and the edit sits inside one piece of formatting; a removed paragraph) into a new manuscript version — so the next delivery has it in all three files (16.3). Edited paragraphs are paired by how alike they are, never by position. Not carried yet, listed as "needs you" (16.5): added paragraphs, edits across formatting, paragraphs the tool reshaped (a caption with its source split off, e-book line splits), and layout changes until the user decides. A file without a tag becomes a new manuscript version. **Layout changes (built 2026-11-28, same day):** a paragraph made a heading in Word (or made text again) becomes the heading answer automatically; a size or alignment change is kept with `book-susanne keep-layout L3 here` (only that paragraph) or `… kind` (the size for every paragraph of its kind: body text, headings, captions, sources, tables), or dismissed with `drop-layout L3`; bold, italic and font changes are not carried (emphasis is content; the font is the spec's). 11.7 accepts a size kept "only here"; 16.5 passes once every change is carried, kept or dropped.

**F8 — Checks.** Every output is compared with the original against the
check list in Appendix A: everything must be identical except the listed
allowed changes. Every run records the result of each check (passed / failed /
not run, with why) in the report (F9). Every check has a test proving it
catches its error. A failed content check blocks delivery: the deviation is put
back to the original before anything goes out (brief §10).

**F9 — One report per delivery** (decided 2026-11-27). Every delivery has
exactly one report, a **PDF** so it reads well for anyone (decided 2026-11-27),
written into the round folder. The brief's "no PDF in this phase" (§1) is about
the book files, which stay DOCX until approval; the report is not the book.
Readable layout: page 1 is an overview — what was done, what needs a decision,
the files that go out — and the details follow. Made on the server from HTML
(the same approach as the analysis report in `romans/`, code copied, not
shared). It holds
everything: the summary of the work, the files that go out and the page count
per print version, the heading table with how sure the tool is of each heading,
the analysis findings (F3), the result of every check, the changes made on
purpose, and remaining technical issues. Its layout is at the end of
Appendix A. Each delivery also includes the book's settings file and the tool
version used ("alle benodigde aanvullende bronbestanden en scripts", brief §11).

**F10 — Interface (until the web page exists).** A command on the server:
Marijke runs the steps (with Claude) and sends the deliveries. LibreOffice and
Source Sans Pro are installed on the server, so all page checks always run.
The web page comes last (F12) and uses this same command.

## Delivery order

Step 0 comes first, so nothing built afterwards can break Kristiaan's live
format-book. Then steps 1–3; the first delivery goes out only when all three
are ready.

0. **Groundwork** — fix romans' old lint and type errors; CI green on GitHub; the release folder and the automatic deploy (T2, T3), with format-book moved to the release folder. Needs the first push to GitHub — the branch is squashed first, so the wrong first brief never reaches the public repo.

1. **Analysis** (F3), and the client questions below. — **done 2026-11-28**: `book-susanne analyze`; first manuscript analysed (round 001, PDF report); findings checked by hand against the manuscript, which corrected the caption and table matching.
2. **Checker** (F8) — built before anything changed leaves the house. — **done 2026-11-28**: every check of Appendix A is in the report; the ones not built yet show as "not run" with the reason.
3. **Structure preview + sample pages** — a copy with heading styles, caption numbers and the three automatic lists (table of contents, figures, tables), plus a few sample pages (F5) (client to-do 2 and 4, "Tabellen Übersicht"). — **built 2026-11-28**: `book-susanne preview` (refuses while a heading is undecided); tried on a copy of the real manuscript with provisional answers — content checks all pass, 123 pages.

→ ~~**Delivery 1** (the brief's first stop): structure preview + sample pages + **the report**. Wait for the client's approval.~~ **Dropped 2026-11-30** (Marijke): the two-delivery stop-and-wait came from the client's AI brief and is not wanted — there is **one delivery**: the complete formatted book together with the analysis report. `preview` and `approve` still exist (sample pages on demand; `approve … --body X` stores a body-text choice), but nothing waits on them.

4. **Full format** — the three DOCX files. — **built 2026-11-28**: `book-susanne format` writes the three files, the report, the settings and the tool version; since 2026-11-30 it needs no approval — the body text is the stored choice or the profile's proposal. Tried on the real-manuscript copy: content checks pass on all three.

→ **The delivery**: the three DOCX files + **the report** (content changes, findings, checks, heading table) + settings file and tool version.

5. **Updates** — delivered images or a newer manuscript version → re-run steps 3–4.
6. **Web page** (F12) — built last; front end only.

## Testing, CI and deployment

**T1 — Test levels** (decided 2026-11-28). All automatic; there is no manual
check in Word on our side — the client opens every delivery in Word before he
approves it.
1. **Every check** in Appendix A, with a correct file (passes) and a deliberately broken file (fails).
2. **Every step** — analysis, structure preview, sample pages, format, print PDF — on made-up manuscripts.
3. **End to end** — a made-up book through all steps. (The proof with a second, different manuscript comes later — Phase 3.)
4. **The real manuscript** — on the server only, never in the repo or in CI (public repo).
5. **`romans/` stays green** — its tests, plus a format-book run with a test manuscript.

**T2 — CI** (decided 2026-11-28). GitHub Actions on GitHub's own machines (free
for a public repo; no load on the server), on every push and pull request to
`master`. Separate jobs for `romans/`, `book_susanne/` and `web/`: lint (ruff),
type check (mypy) and tests. LibreOffice and Source Sans Pro are installed in
CI, so the page checks run there too. romans' old lint and type errors are fixed
first, without changing behaviour, so CI starts green (decided 2026-11-28).

**T3 — Deployment** (decided 2026-11-28). The live tools — format-book and the
web page — run from a separate release folder on the server, never from the
work folder. A small scheduled job on the server checks every few minutes for a
new `master` version whose CI passed and deploys it automatically: install,
smoke tests (a format-book run, a KDP susanne run on a made-up manuscript, the
web page answering), then switch over. If a smoke test fails, it switches
straight back and reports it. A deploy waits while a job is running, so nobody
gets a new version in the middle of their work. The server pulls from GitHub;
GitHub never gets access to the server. The scheduled job is registered as an
Opus routine (`config/routines`), like the other scheduled jobs on the server.

## Operations and data

- **O1 — Where books live.** Book projects (F1) live on the server outside the release folder, so a deploy never touches them — and never in the repo.
- **O2 — One job at a time.** Jobs run one after another in a queue: LibreOffice and the PDF engine are memory-hungry, and the server's 7.6 GB is shared with everything else. The web page shows the place in the queue.
- **O3 — Errors.** If a step fails, the user gets a clear message and nothing half-finished is offered for download; the failure and its log are kept in the round folder. A book like the first one (about 28,000 words) should take a few minutes per step, not more.
- **O4 — Reporting to Marijke.** Failed jobs, failed smoke tests and switched-back deploys are reported to Marijke as a note in her Opus inbox.
- **O5 — Upload safety** (F12). Only `.docx` is accepted (no macro files), with a size limit; every file is checked before processing. The password is stored hashed; login attempts are limited.
- **O6 — Approvals.** The client's approval of each delivery is recorded in the book's settings (date, by whom). The print PDFs (F11) are only made after Delivery 2 is approved (brief §1, stop rule).
- **O7 — Retention and backup** — book projects stay until Marijke deletes them (or the user, through the web page). They are backed up like Memoria: nightly, encrypted, off the server to OneDrive, with 7 daily, 4 weekly and 12 monthly copies, covered by the weekly restore test (I8). — **built 2026-11-28**: `deploy/backup.py`, its own encrypted OneDrive folder and a weekly restore test that checks every original's checksum.
- **O8 — Correction rounds** — every round is kept; manual changes in a delivered file are carried into the next version (F13, I9).

## Acceptance criteria

- [ ] Analyse on the first manuscript lists its outline and counts of images, tables and footnotes that match a manual count, plus its empty paragraphs, wrong language tags and advice per image.
- [ ] Format produces the three DOCX files; each passes the file checks that predict Word's repair prompts (Appendix A, 14.2), and the table of contents, list of figures and list of tables fill in on field update.
- [ ] All [gate] checks in Appendix A pass on all three files.
- [ ] The print versions match the spec table.
- [ ] The e-book DOCX has no page-number fields, no empty paragraphs and no manual line breaks; its table of contents entries are links.
- [ ] The original manuscript file is byte-identical before and after every run.
- [ ] Every step runs with no AI and no outside service — everything happens on the server.
- [ ] Re-running on a newer manuscript version keeps the settings and answers.
- [ ] A swapped-in image keeps its place, size, caption and number.
- [ ] A non-technical user runs every step through the web page without help (F12, built last).
- [ ] Every check in Appendix A has a test that proves it fails on a deliberately broken file.
- [ ] Tests run on synthetic fixtures only — no client manuscript in the repo or CI (public repo).
- [ ] CI is green on `master` for `romans/`, `book_susanne/` and `web/`. (`romans/` and `deploy/` green since 2026-11-28; `book_susanne/` and `web/` get their jobs with their first code.)
- [x] A deploy with a failing smoke test switches back to the previous version by itself (tested on purpose 2026-11-28: a failed post-switch check switched back; a failed smoke test never switched; a rollback held).
- [ ] format-book runs from the release folder, not from the work folder.

## Phase 2 — after the client approves the DOCX files

- **F11 — Print PDFs** — `Paperback_Formatted.docx` and `Hardcover_Formatted.docx` exported to print-ready PDF on the server (LibreOffice): fonts embedded, no crop marks, no password (brief §11). Every check runs again on the PDFs, including that the content is unchanged; the page checks then run on exactly what gets printed. KDP needs a PDF for print (decided 2026-11-27, Q23). — **built 2026-11-28**: `book-susanne print-pdf` (only after Delivery 2 is approved) writes `Paperback_Print.pdf` and `Hardcover_Print.pdf` from exactly the approved files (checksums recorded at delivery): exact 6 × 9 in pages, every font embedded, images not recompressed, German hyphenation. The contents and list page numbers are set to the PDF's own pages (the only difference from the approved DOCX, checked). Checks on the PDF: every word and number of the book file appears in the same order (page numbers, list labels and repeated table headers aside; hyphenation ignored), page size, KDP page range and inside margin, blank pages, fonts, contents page numbers, valid file.
- No EPUB: KDP takes the e-book as DOCX, so `Ebook_Formatted.docx` is the e-book delivery (Q23).

## Phase 3 — a second book (later)

Not now (decided 2026-11-28). Later, prove that the tool works for any book: a
second, different non-fiction manuscript (real or made-up — decided then) runs
through all steps without code changes, only its settings differ. Until then,
"reusable" is a design rule: nothing book-specific in the code.

## Web page — front end, built last

**F12 — Web page** at `kdp-formatter.marijkevalk.nl` on Marijke's server, with
its own password (not the shared Opus login), HTTPS only (decided 2026-11-28).
Front end only: it calls each app's own command and holds no formatting logic,
so `romans/` and `book_susanne/` stay independent (I3). Its code lives in its own
folder, `web/`, at the repo root (I6).
- **Choose** — two options: **KDP romans** (the romance formatter in `romans/`) and **KDP susanne** (this tool).
- **Upload** — the manuscript (DOCX); for KDP romans also the book details the romans formatter needs (title, subtitle, series, pen name).
- **Tool decisions** — KDP susanne decides unclear headings itself (changed 2026-11-30; see F4): one upload runs analysis and formatting in one go, the picks lead the report, and the book page shows them as corrections. The deeper delivery steps still run one at a time there.
- **Report** — the report is published on the site: readable in the browser, and downloadable. KDP susanne: its PDF report (F9). KDP romans: the verification report, plus a separate button for the AI quality analysis (PDF; takes longer) (I7).
- **Download** — the formatted manuscript files.

**Built 2026-11-28:** `web/` (FastAPI), tested with stand-ins for the tools: login with its own hashed password (scrypt), five wrong tries per 15 minutes, signed session cookie (HTTPS only, SameSite strict), a CSRF token on every form; upload checks (O5: `.docx` only, no macros, 60 MB; images PNG/JPEG/TIFF); KDP susanne — new book, the questions as a form, one button for the next step (analysis → Delivery 1 → approval with the chosen sample page → Delivery 2 → approval → print PDFs), image swap, hand-edited upload, reports readable in the browser, downloads confined to the book's rounds; KDP romans — manuscript plus book details, the formatted files and verification report, and the AI analysis as its own button. Long steps run one at a time in the background and hold the deploy's job lock. **Not online yet:** DNS, the service user, the service and the Caddy block are one-time server steps (`web/SETUP.md`).

## Out of scope

- The cover.
- Uploading to KDP.
- Proofreading or content editing.
- Fixed-layout e-books.
- EPUB files — KDP takes the e-book as DOCX.

## Decisions

- 2026-11-27 — **Reusable**: a tool for any non-fiction book, not a one-off.
- 2026-11-27 — **Self-service on Marijke's server**: people run it themselves through a web page on her server (`kdp-formatter.marijkevalk.nl`, its own password); LibreOffice runs there under the hood.
- 2026-11-27 — **Independent code**: no shared code with `romans/`.
- 2026-11-27 — **One report per delivery, as a PDF**: analysis findings, heading certainty, check results and summary together, easy to read for anyone (F9). The book files stay DOCX.
- 2026-11-27 — **Client questions sent** to Kristiaan (21 questions).
- 2026-11-27 — **Delivery formats**: e-book as DOCX, print as PDF (phase 2, F11), no EPUB; no bleed; colour or black-and-white not asked.
- 2026-11-27 — **No AI in the tool**: rule-based, deterministic; structure detection asks the user when unclear.
- 2026-11-27 — **Formatting only**: no content check at all — confirmed by the client's corrected brief.
- 2026-11-27 — **Sources**: the client's specs and to-do list plus his corrected "formatting only" brief; the earlier, wrong brief is dropped.
- 2026-11-27 — **Typed bullets and numbers stay typed text** (only styled, never converted), so not a single character changes. The first manuscript has no typed bullets; its typed numbers are in headings. Watch: the brief's e-book section asks for "echte lijsten" (§9) — for a future book with typed bullets, decide then.
- 2026-11-27 — **Manuscript version not asked**: the tool re-runs on a newer version anyway (F1).
- 2026-11-27 — **Font**: keep "Source Sans Pro" exactly as the manuscript names it; headings keep their current bold (existing emphasis); headings set by hand at another size (three chapter titles at 20 pt) get the style's size (18 pt) and are listed.
- 2026-11-28 — **Testing, CI and deployment** (T1–T3): five automatic test levels, no manual Word check; CI on GitHub's machines for all three folders; romans' old errors fixed first; automatic deploy after green CI from a separate release folder, with smoke tests and automatic switch-back.
- 2026-11-28 — **Web page with two options**: "KDP romans" and "KDP susanne" at `kdp-formatter.marijkevalk.nl` (own password); upload, report on the site, download; front end only, built last (F12).
- 2026-11-28 — **Retention and backup**: book projects kept until deleted by hand; backed up like Memoria (O7).
- 2026-11-28 — **Manual changes carried over**: every round kept; edits made by hand in a delivered file go into the next version, in all three files (F13).
- 2026-11-28 — **Language**: report and web page in English (I10).
- 2026-11-28 — **Second-book proof later**: moved to Phase 3 (I11).
- 2026-11-28 — **Client answers received**: all decided except the body text (Q14), which he chooses on the sample pages. Changes from our proposals: tables get all lines (Q12); only chapters start on a new page, subchapters get space (Q1); the one link is removed (Q22).
- 2026-11-30 — **The tool decides unclear headings itself** (Marijke): uncertain lines no longer block a run with questions; the tool formats with its best pick and lists every pick at the top of the analysis report, where it can still be corrected (F4, F12). The web page's KDP susanne flow follows: one upload gives the analysis report and the formatted book; the list page shows every book with its input and both outputs.
- 2026-11-30 — **Look and report tuned on the first full run** (Marijke): no dot leaders in the table of contents and the lists; chapters start 0.12 of a page down instead of a quarter (Q2 revised); a caption followed by a source line keeps with it, so figure + caption + source stay together; the delivery report starts with a results overview for the controller (verdict, key findings with counts, outcome per file, the files), then a page with every finding in detail, then the checks with details (F9 layout revised).
- 2026-11-30 — **Front matter and TOC tuned, second round** (Marijke): the title page keeps the manuscript's own layout — its blank lines are no longer removed (0.3, 11.8, 13.2 adjusted); the imprint keeps together on one page including the Hinweis; the table of contents and the lists get page numbers in the e-book too (Word fills them on opening). The colon in the TOC after "Quellenverzeichnis:" comes from the manuscript's own heading — formatting-only means the tool won't remove it; the clean fix is in the manuscript.
- 2026-11-30 — **One delivery** (Marijke): the two-delivery workflow (structure preview → approval → full format → approval) came from Kristiaan's AI brief and is dropped. One run gives the complete formatted book (e-book, paperback, hardcover) together with the analysis report; the web upload chains analyze → format. The body text is the stored `approve --body` choice or the profile's proposal; `preview`/`approve` remain as optional commands, and the print PDFs still require the stored approval (O6).
- 2026-11-30 — **Streamlined book-wide, fourth round** (Marijke; every point is a generic rule in the code, so the whole book behaves the same): list spacing equals the normal paragraph distance everywhere; a blank line above a quote's attribution is removed wherever it occurs; quotes and letters keep their line breaks in the e-book too (a converted break split a quote — critical); the fictional letters keep exactly the manuscript's blank-line rhythm and hold together as one block (own page when they no longer fit); the e-book is ragged right and starts chapters at the top (the fixed spacer read as blank lines; the spacer stays print-only); the e-book's contents page numbers are pre-filled from a rendering (Word proved unreliable at filling them); the space above a subchapter/subheading is exactly the style's own, whatever precedes it; captions sit tight above their source line and get 6 pt above when they follow a table; table rows take their height from their text (no fixed heights), text vertically centred everywhere; a follow-up line "indented" with a stray leading space under a list item gets the item's real indent; new checks 15.9 (quote blocks) and 15.10 (list blocks) verify all this in every report. The formatter-idempotence guarantee — formatting a formatted book changes nothing — is built and tested (2026-12-01): generated artefacts (lists, spacers, bookmarks, caption fields) are disposable and every rule re-applies to its own output.
- 2026-12-01 — **Nothing is chosen twice** (Marijke): the book project is the memory — profile, corrections, body choice and versions live in its settings. The web now completes that: a newer manuscript version uploads into the *same* project from the review page (`add-version` + analyze; corrections and profile kept), and a brand-new book can start with another book's corrections ("Start with the corrections of …", via the new `adopt` command). Each card links "Review / new version".
- 2026-12-01 — **The web flow reviews before it formats** (Marijke): upload (with a profile choice) runs the analysis only; a blocking review page then shows what the tool saw — the counts with certainty colours, the picks as dropdowns (corrections save without formatting), the full inventory and report, and a profile switch (re-analyses) — and one button makes the complete book. Later (noted): per-element previews with live adjustment, and a more interactive first analysis when the tool doubts whole blocks. Susanne-only for now; the flow is already profile-driven, so other flavours reuse it (I12).
- 2026-12-01 — **Two list flavours; bold lead-ins steer via the picks** (Marijke): a list whose items span several lines (a line break in an item, or an indented follow-up line) reads as loose paragraphs — paragraph distance between items, line distance inside an item; a simple one-line-per-item list stays at line distance. And the bold lead-ins that sometimes read with and sometimes without a blank line are not a spacing rule but a classification difference (subheading vs emphasised text): corrected per line via the picks list, no new machinery.
- 2026-12-01 — **The element inventory is its own first step** (Marijke): before anything is formatted, the analysis round writes `Element_Inventory.html/pdf` next to the report — first the counts per element with the settings the formatted book will apply, then the whole book as one flat sequence of elements. The web overview links it under the analysis report. Also built: the idempotence guarantee with its test (formatting twice is byte-stable, print and e-book); tables keep together as one block in print when they fit a page (too-tall tables still break between rows; header repeats); widow/orphan control confirmed on every style.
- 2026-11-30 — **Profiles named, code fully generic** (Marijke): the questionnaire answers came from **Susanne** (not Kristiaan — the record above predates this correction); her flavour now lives in `susanne_pe_profile.yml`. Three profiles exist: `default_profile` (neutral base), `susanne_pe_profile` (her answers + the 2026-11-30 look decisions), and `sk_romans_profile` (placeholder for the romance flavour, I12). Every element value that still sat in the code (imprint size, front-title size/offset, the contents' number gap, caption-source and caption-after-table spacing, the numeric-column share, the attribution length) moved into the profiles; `"default"` in an older settings file still resolves.
- 2026-11-30 — **Trailing colons on headings are removed** (Marijke; supersedes the second-round note that the tool keeps them): a heading that ends with a colon ("Quellenverzeichnis:") loses it, in the book and its table of contents (0.21). This is the tool's only text change; the report announces every removal in a "Content changes" box at the top of page 1, and check 1.x compares with the removal in mind.
- 2026-11-30 — **The manuscript's display layout is sacred, third round** (Marijke, critical): when the tool is unsure whether a bold line is a subheading or an emphasised sentence, it now keeps it as text — a wrong "text" pick looks exactly like the manuscript, a wrong "subheading" pick visibly changes it (F4 rule; these lines still appear with the tool's picks for correction). Further: the whole front matter and italic blank lines (letters) keep their layout (0.3); paragraph indents stay (0.2 — arrow lines under bullets); list items keep their line breaks in the e-book (0.5); every list gets the same space before and after (Q13); a quote's coloured attribution line binds to its quote (no gap, same page); table cells are vertically centred with a little padding and "=" counts as numeric for right alignment (Q12); the lists of figures/tables get a hanging indent; the chapter spacer also applies to the e-book; stray edge spaces are removed and counted (0.20); the report lists every hyphenated word from the print rendering (Word breaks section).
- 2026-12-02 — **E-book only for now**: `format` delivers the e-book + report; the print editions return later via `preview`/`print-pdf` when wanted.
- 2026-12-02 — **Overview page with three blocks**: the report's page 1 is a large "Overview" — Content changes, Recommendations, Tests — and the web done screen shows the same blocks (`overview.json` per round). A finding appears in exactly one place, decided by who acts on it: manuscript-side findings (low-dpi images 6.6, missing caption 7.1, level skip 13.6, dead link 10.2) are Recommendations; Tests holds only the tool's own guarantees, in five promise groups (text untouched / structure / layout / images / stable result), so red there means: do not deliver.
- 2026-12-02 — **Numbered-headings detection is the default** (`detection.numbered_headings_only: true` in default and susanne profiles; sk_romans keeps false): an unnumbered bold line is a pick, not a heading. Exceptions that stay certain: the front matter (before the first chapter) and a large bold line listed in the typed table of contents (Danksagung, Glossar). A bold x.y.z line is a certain subheading.
- 2026-12-02 — **List rules refined**: an item longer than one printed line (`list.multiline_chars`, 100) makes the whole list read as loose paragraphs; a stray indent or a long sentence closing with a full stop never counts as a follow-up line; the bullet takes the text colour (a paragraph-mark colour the manuscript left behind is cleared).
- 2026-12-02 — **Attribution binding widened**: up to 160 characters (`quote.attribution_max_chars`), and a plain short line without a closing full stop directly under an all-italic quote binds as its attribution too.
- 2026-12-02 — **Page-flow rules**: a caption never starts a page away from its image or table; a table without a caption still gets air before the following text; a one-line body paragraph (`body.keepnext_chars`, 80) is never the last thing on a page while the text continues (before a heading it may close the page).
- 2026-12-02 — **An opsomming counts as one element** in the inventory (consecutive items group into one "list" entry with its item count); blank lines are the tool's job and left out of the listing.
- 2026-12-02 — **Client answers on the alignment points** (via the status message): a paragraph's first line never sits alone at a page bottom → widow/orphan control, confirmed on in every style the book uses; tables on one page when they fit (built 2026-12-01), a too-tall table may break; table rows at the same spacing → the uniform cell margins already do this; bold lead-ins streamlined → manuscript blank lines go and the style spacing is the same everywhere. No new code needed; all three verified against the current output.
- 2026-12-02 — **List-item spacing stays 8 pt**: the client's annotation asked for 6 pt between the numbered fundraising steps; Marijke keeps the book's one uniform paragraph distance (body `after_pt`, 8 pt) — consistency over a one-off value.
- 2026-12-02 — **Q14 decided — body text 11 pt / 16 pt** (variant A): the client asked for "a little bit more space between the lines in the normal text", which confirms Marijke's provisional pick; `susanne_pe_profile` carries it as its base (default_profile stays 10.5 / 14).
- 2026-12-02 — **More air around subchapter headings** (client: "between the chapter more space", on 6.2): `susanne_pe_profile` subchapter spacing goes from 18/8 pt to 24/10 pt (before/after). The reviewed book also confirmed the body-text wish was against 10.5/14, so variant A (11/16) is a real increase.
- 2026-12-02 — **Contents follows the typed depth**: the automatic table of contents goes as deep as the author's typed one — x.y.z entries there (matched on the leading number against the real heading levels, so differing wording and re-runs stay stable) pull in level 3, with a `toc 3` style; the last entry never sits alone on a page.
- 2026-12-02 — **Attribution binds in the split path too** (critical, the "Anonymes Zitat" case): when the author packs quote, name and the next paragraph into one paragraph with line breaks, the e-book split now judges each piece by its first line and binds a short unterminated line under an italic quote.
- 2026-12-02 — **Tables**: keep together in the e-book as well (the Word review shows pages); air above and below a table (`table.before_pt` / `text_after_pt`, 10 pt); empty paragraphs inside cells go, so the vertical centre is true.
- 2026-12-02 — **Lists**: every item carries the same hanging indent (`list.indent_cm`), whatever the manuscript's numbering definitions did; a stray indent on the paragraph after a list is cleared.
- 2026-12-02 — **Letters stand alone**: a letter block gets its own page (break before and after).
- 2026-12-02 — **Figures and captions**: air above an image (`figure.before_pt`, 10 pt) and a small gap between image and caption (`figure.caption_gap_pt`, 4 pt); subheadings get 16 pt above (was 12); a lead-in line inside the sources ("Bücher über …:") reads at body size.
- 2026-12-02 — **Page numbers in the e-book file**: a bare centred page number in the footer, for the Word review (e-readers drop footers on conversion); 13.1 allows exactly that and nothing more.
- 2026-12-02 — **Tables span the text width** (columns keep their share), and the keep-together block now survives the cell-cleaning pass (it was silently lost — the smoothie table proved it).
- 2026-12-02 — **List indent like the original, uniform**: every item at 1.27 cm with a 0.63 cm hanging bullet (`list.indent_cm` / `hanging_cm`); subheadings get 6 pt after (was 0).
- 2026-12-02 — **New element: lead-in (tussenkopje)**: a bold one-liner at body size whose ending announces a section — a question, a colon (≤160 chars) or no punctuation (≤80) — becomes a positively recognised element (36 in pe-buch, picks dropped from ~45 to 9): stays bold at body size, 12 pt above (`lead_in.before_pt`), bound to its section, not in the contents. A full stop, an exclamation or a formula stays an emphasised sentence. An answered line is never overridden.
- 2026-12-02 — **More air around images**: `figure.before_pt` 14 (was 10), `figure.after_pt` 8, caption `after_pt` 12 — an image block now clearly stands off from the text on both sides.
- 2026-12-02 — **Lead-in refinements**: a question anywhere in the line counts; a bold line a list follows directly (no blank between) is a list intro, not a lead-in (5 of 37 in pe-buch); consecutive lead-in lines sit at line distance; lead-ins are cleaned to the margin. A short sentence (capital start, closing full stop) after a list is its own paragraph — its stray indent and stray leading space are both ignored.
- 2026-12-02 — **Tables centred, columns autofit**: the table sits centred with each column as wide as its widest text (Word autofit; the grid is capped at the text width). A page-filling table (> 12 rows, the glossary) flows from its title instead of block-keeping. Italic blanks that turn out not to belong to a letter are removed like any other blank.
- 2026-12-02 — **Lead-in ruleset v3** (shared `lead_in_text`, also used by the e-book splitter so split-off kopjes are styled in the same run): a label ("Risiko 1: …", ≤160) whatever its ending; a bold question (≤160); a colon fragment ≤80 bold or not ("Beispiel ohne Leverage-Effekt:", "Vorteile für den Privatinvestor:"); a bare bold line ≤80. Long colon lines (the Universitäten intros, 119/91) flow with their list — length decides, the earlier list-intro exclusion is withdrawn. 55 lead-ins in pe-buch.
- 2026-12-02 — **A list item breaks a letter block** (a letter has no bullets): the italic quote list with arrow lines is no longer page-isolated; only the real Capital-Call letter is. The list pass ignores empty paragraphs, so a hidden indented blank no longer steals the list's end spacing (the arrow line has its 8 pt back).
- 2026-12-02 — **Table width v3**: full text width with the manuscript's column proportions; a numeric column first claims the width its longest value needs (the € amounts stay on one line); fixed layout with matching cell widths, so nothing runs past the right margin (8.1 keeps its old balance, the smoothie amounts fit).
- 2026-12-02 — **Correction: colon lines up to 160 chars are lead-ins after all**, the Universitäten intros included — Marijke's final call reverses the length split of the same evening.
- 2026-12-02 — **Tussenkopjes are bold** (final): a plain sentence ending in a colon (a quote introduction: "… erklärt Julia Bernhardt:") is body text; only the unmistakable label pattern ("Risiko 1: …") counts unbolded. 38 lead-ins in pe-buch; this also restored full re-run reproducibility (14.4 passes on the real book).
- 2026-12-02 — **Tussenkopje rule, settled**: the first rule restored (bold one-liner; ?/: up to 160, bare up to 80; ./!/= stay text) plus one addition: an unbolded SHORT fragment (≤ 6 words, ≤ 60 chars) ending in : or ? ("Hier ein Beispiel:", "Beispiel ohne/mit Leverage-Effekt:") counts too — a full sentence ending in a colon (a quote introduction) never does. 45 lead-ins in pe-buch.
- 2026-12-02 — **Headerless tables align their first value**: the first row's cell in a numeric column is right-aligned when it is itself numeric (the smoothie 50.000 €); a real header title stays left.
- 2026-12-04 — **The author's reconciled file (v2) formats clean**: tracked changes are accepted up front (Opus delivered an accepted copy; tool-side acceptance can follow), INCLUDEPICTURE-linked images become embedded images (0.22 — they were exactly the re-pasted low-dpi set), and a Word field TOC is replaced like a typed one (scan strips trailing page numbers; 1.9/13.7 exempt TOC-internal PAGEREF/HYPERLINK fields and INCLUDEPICTURE).
- 2026-12-04 — **German style names recognised** (Listenabsatz = List Paragraph) in the list pass; 15.10 accepts the deliberate paragraph distance; source entries (bulleted, with italic titles) never give up a "tail" — gate 0 and full re-run reproducibility on the real v2 file.
- 2026-12-04 — **Citations in quotes are always italic (0.23)**, the author's wish: every „…“ span of citation length (≥ 40 chars) in body text and list quotes is set in italics, also when the sentence continues after the closing quote; quoted terms, titles, source entries, kopjes stay. The 2.1 italic check lifts the original over the same spans, so only real differences remain. 13 paragraphs changed in v2; gate clean, reproducibility holds.
- 2026-12-04 — **Chapter and figure references are clickable (0.24)**: "Kapitel 6.2" / "Abbildung 3.8" in the running text link to the heading's or caption's own bookmark (11 links in v2, all targets exist); 10.1 ignores links to our own bookmarks on both sides; re-runs never double-wrap.
- 2026-12-04 — **Tracked changes are accepted at upload** (`revisions.accept_tracked_changes`, called from `add_version`): the stored original is the document as Word shows it — insertions kept, deletions dropped, format-change records resolved, deleted paragraph marks merged; `versions.json` records how many were accepted. The raw author v2 (309 revisions) now formats clean straight from upload.
- 2026-12-04 — **List explanations hang under their item (0.25)**: a plain paragraph between two items of the same list gets the list's text indent — it is the item's own explanation (Kristiaan's p. 57, Marktnachfrage/Wettbewerbsumfeld) — unless it ends in a colon, which announces the next list. The stray-indent cleanup now leaves these sandwiched paragraphs alone. On pe-buch v2 exactly 2 paragraphs are touched; all 8 colon intros stay at the margin.
- 2026-12-04 — **A list item never splits across a page** (`w:keepLines` on every real bulleted item): the bracketed tail of the Kundenbindung item landed alone on the next page. Headings already kept their lines; list items now do too.
- 2026-12-04 — **Stray mid-sentence line breaks joined (0.26)**: a manual line break whose text ends on a lowercase word or digit is the author's old-layout residue and becomes a space (a word divided at the line end joins directly, e.g. Black-/stone); breaks after finished text (quote attributions), after header-like lines and inside italic runs stay. Shared rule in `structure.join_soft_breaks`, mirrored by the checker (1.x census, 5.1 both sides canonicalised). On pe-buch v2: 9 joined, 19 deliberate breaks kept.
- 2026-12-05 — **0.26 also joins a break after a comma**: a comma never ends a sentence or a header line, so a manual break right after one is always mid-sentence (the Freshfields/Poellath law-firm list). Real book: 10 joined, gate clean.
- 2026-12-05 — **Format delivers e-book + paperback** (Marijke, corrected same night): the paperback is the reviewed e-book — same look, same ragged-right text, no print re-typesetting — **plus** mirrored print margins (the client-confirmed values), the centred page-number footer and the embedded-fonts flag; the **e-book itself carries no page numbers** any more. `paperback_setup` derives it from the e-book file; its 14.4 re-derives and compares. Both files named after their kind; the done page offers both downloads. No hardcover. Checker: a caption source already separate in the manuscript is no longer rejoined (`split_sources`, 0.16).
- 2026-12-05 — **E-book contents and lists without page numbers** (Marijke): the e-book's table of contents and figure/table lists show titles and links only (`toc_numbers=False`, TOC fields get `\n` so Word's refresh keeps numbers out); the paperback is now the two-pass numbered build with `paperback_setup` on top, so its contents and lists keep their page numbers.

## Open questions

Status per question: **open**, **asked**, or **decided** (with the answer).

### For us

- **I1 Page rendering** — **decided 2026-11-27:** the tool runs on Marijke's server, and LibreOffice runs there under the hood (with Source Sans Pro installed), so all page checks always run. Users install nothing.
- **I1b Access** — **decided 2026-11-27:** a web page on Marijke's server at `kdp-formatter.marijkevalk.nl` with its own password, not the shared Opus login (decided 2026-11-28; F12) — the tool has to ask questions, which a one-shot command like format-book can't.
- **I2 Hardcover rules** — **checked 2026-11-28** on KDP's live help page ("Set Trim Size, Bleed, and Margins"): 6 × 9 in is a hardcover trim size; hardcover takes 75–550 pages (black ink, white or cream paper); the margin table is the same as for paperback (inside 0.375–0.875 in by page count, outside at least 0.25 in without bleed). So the hardcover interior is the paperback's (Q20); 11.13 checks they are identical, 12.1 checks the page range per format.
- **I3 Shared code with `romans/`** — **decided 2026-11-27:** fully independent; copy the few pieces we need, so a change here can never break Kristiaan's format-book.
- **I12 One engine, many profiles** — **open (sketched 2026-11-30, Marijke):** the long-term shape is one generic engine with a closed element vocabulary and a profile per book flavour (`default`, a non-fiction profile, a `steamy_novel` profile replacing the separate `romans/` code). Needs: romance elements (scene breaks, part pages) in the vocabulary, romans' AI quality analysis as an optional step, and a revisit of I3. Prerequisites first: the in-code element constants move into the profile, the element inventory lands in the PRD and the report, and the second-book proof (I11).
- **I5 Planning** — the brief (§12) asks when the sample pages and the three DOCX files will be delivered. — decide later (once the analysis step is built).
- **I6 Web page code** — **decided 2026-11-28:** its own folder `web/` at the repo root, next to `romans/` and `book_susanne/` — a thin front end that calls both apps' commands.
- **I7 KDP romans on the web page** — **decided 2026-11-28:** both — the word-for-word verification report (as format-book gives now), plus a separate button for the AI quality analysis (`bookcraft analyze`, PDF; takes longer). The romans steps themselves stay as they are.
- **I8 Retention and backup** — **decided 2026-11-28:** kept until deleted by hand; backed up like Memoria (nightly, encrypted, off the server; 7 daily / 4 weekly / 12 monthly; weekly restore test) — O7.
- **I9 Correction rounds** — **decided 2026-11-28:** every round is kept; the user may edit a delivered file by hand, and the tool carries those changes into the new version, in all three files (F13).
- **I10 Language** — **decided 2026-11-28:** the report and the web page are in English; the book itself stays in its own language (German).
- **I11 Second manuscript** — **decided 2026-11-28:** not now; a later phase (Phase 3).

### For the client (Kristiaan)

Asked 2026-11-27, answered 2026-11-28. All values are in the spec table above.

**A. Chapters and headings**
- **Q1 Between chapters** — **decided:** chapters with one number (1 … X) start on a new page; numbered subchapters (1.1 …) don't — only space, at least one blank line ("Große Kapitel … bitte neue Seite, kleiner Kapitel … nur mit Abstand mind. Blank").
- **Q2 Chapter titles** — **decided:** left-aligned, chapter starting a little down the page (0.12; a quarter page until 2026-11-30 — too deep, Marijke).
- **Q3 Numbered subchapters** — **decided:** 18 pt before; two-line headings with the second line under the text.
- **Q4 Unnumbered subheadings and example titles** — **decided:** 12 pt before.
- **Q5 Examples and definitions** — **decided:** as now, bold title only, no numbers.

**B. Table of contents and lists**
- **Q6 Typed table of contents** — **decided:** replace it with the automatic one ("this one was only a placeholder"); still compared with the headings first (4.7).
- **Q7 Table of contents depth** — **decided:** chapters and numbered subchapters.
- **Q8 Placement and titles** — **decided:** table of contents at the front after the imprint; lists at the back; "Inhaltsverzeichnis", "Abbildungsverzeichnis", "Tabellenverzeichnis".

**C. Figures, tables and captions**
- **Q9 Numbering scheme** — **decided:** per chapter, for figures and tables.
- **Q10 Caption look** — **decided:** as proposed.
- **Q11 Figures** — **decided:** as proposed.
- **Q12 Tables** — **decided:** all table lines (full grid) instead of horizontal lines only; the rest as proposed.
- **Q13 Lists** — **decided:** as proposed.

**D. Text and font**
- **Q14 Body text** — he asked: "lets check, is it much bigger? Why so much space?" Answer: it is smaller and tighter than now — the manuscript is 11 pt with 16.0 pt from line to line; the proposal is 10.5 pt with 14.0 pt (measured from the font: Word's single line in Source Sans Pro is 1.257 × the font size). — **to choose on the sample pages** (F5 shows variants side by side).
- **Q15 Other sizes** — **decided:** as proposed.
- **Q16 Font** — **decided:** installed on his computer; every part of the book in Source Sans Pro. E-book font left to the reader (§9).

**E. Pages**
- **Q17 Page numbers** — **decided:** as proposed.
- **Q18 Running heads** — **decided:** none.
- **Q19 Front matter** — **decided:** as proposed.
- **Q20 Paperback and hardcover** — **decided:** the same interior, unless KDP needs different hardcover margins.

**F. Print and delivery**
- **Q21 Colour and bleed** — **decided 2026-11-27:** colour or black-and-white is not asked (it doesn't change the layout). No bleed: no image reaches the page edge; 6 images slightly wider than the text area (up to 13.2 cm vs 12.6 cm) are scaled down in proportion to fit.
- **Q22 Links** — **decided:** the one link (in chapter 3.3, pointing to an unrelated Wikipedia page) is a mistake and is removed; the linked words stay (0.12).
- **Q23 Export** — **decided 2026-11-27:** e-book as DOCX; print as PDF (KDP needs it), made in phase 2 (F11); no EPUB.

### For the client — from the analysis (round 001, 2026-11-28)

Found in the first manuscript; the report's page 1 lists them. Not yet asked.

- **Q24 Third numbering level** — 4 headings are numbered 4.2.1–4.2.4 (14 pt bold). The specs name chapters (1) and subchapters (1.1) only: format them like subchapters, and do they go in the table of contents? — **decided 2026-11-30 (Marijke):** subchapters, in the table of contents, as the manuscript's own typed contents lists them.
- **Q25 Tables** — of 6 tables, 3 carry a figure caption ("Abbildung 5.1, 7.1, 8.1") and count as figures; 1 has no title; 2 are lists (abbreviations, glossary) that need none. So the list of tables would stay empty: keep them as figures, or add table titles to the manuscript? — open
- **Q26 Caption without a number** — the questionnaire (4 images) has the caption "Abbildung: Fragebogen, …" without a number. Number it (adds text), or leave it out of the list of figures? — open
- **Q27 Images** — 2 images have no caption (not numbered, not in the list of figures); 13 images are below 300 dpi at print size (220–265 dpi). Better files for those 13? — open
- **The 26 heading questions** (lines that could be headings or normal text) are in the report, *Headings → Questions*; answers go in with `book-susanne answer`.

## Appendix A — Check list

Every output is compared with the original manuscript. **Everything must be
identical, except the allowed changes in section 0 below.** Anything else that
differs is a failure. This is a technical integrity comparison, not a content
review (client brief §2).

### How the checks work

- **Deterministic.** Every check is plain code: the same files in give the same result out. No AI anywhere.
- **Results.** Each check reports passed / failed / not run (with why). Never "passed" unless it actually ran.
- **Independent.** The checker reads the files with its own code, not the formatter's, so a bug in one is caught by the other.
- **Proven.** Every check has a test that feeds it a deliberately broken file (an italic dropped, a number changed, a footnote removed, two paragraphs swapped …) and proves it fails. A check that cannot fail proves nothing.
- **Tags:**
  - **[gate]** — a content check: if it fails, nothing goes out until the deviation is put back to the original (brief §10).
  - **[print]** — paperback and hardcover, each checked separately. **[ebook]** — the e-book only. No tag — all three outputs.
  - **[renderer]** — needs LibreOffice to lay out the pages (installed on the server); if it fails, "not run".
  - **[person]** — the tool finds and lists it; a person decides or looks.
  - **[network]** — needs an internet connection; otherwise "not run".

### 0. Allowed changes

Always listed in the report, with counts. Nothing else may differ.

- **0.1** Heading styles applied — heading text unchanged.
- **0.2** Paragraph and character styles applied; manual font, size and spacing replaced by styles. Emphasis (bold, italic, …) is never touched. The manuscript's own paragraph indents stay (2026-11-30): they carry display layout such as arrow lines under list items.
- **0.3** Empty paragraphs used as spacing removed — except in the front matter (title page, imprint, dedication) and italic blank lines (the fictional letters), which keep the manuscript's own layout (2026-11-30, Marijke).
- **0.4** Typed bullets and numbers get a list style — the typed characters themselves stay; nothing is converted to Word numbering.
- **0.5** Manual line breaks turned into paragraph breaks **[ebook]** — except inside list items, which keep theirs so the text stays under its bullet (2026-11-30).
- **0.6** Manual page breaks replaced by the agreed chapter-start rule.
- **0.7** Typed caption numbers replaced by Word number fields that show the same number.
- **0.8** Generated content added — only what the brief allows (§2): table of contents, list of figures, list of tables, page numbers, number fields, navigation links. Running heads only if the client agrees.
- **0.9** Language tags set to the book's language.
- **0.10** Images swapped for files the client delivered (old and new file listed per image).
- **0.11** The typed table of contents replaced by the automatic one — approved by the client 2026-11-28 (Q6: "this one was only a placeholder"). It is still compared with the headings first (4.7).
- **0.12** The one hyperlink (chapter 3.3; it pointed to an unrelated Wikipedia page) removed; the linked words stay — approved by the client 2026-11-28 (Q22).
- **0.13** Changes the user made by hand in a delivered file, carried into the new version (F13) — each one listed.
- **0.14** Line breaks at the very start or end of a paragraph removed — they only add empty space.
- **0.15** In numbered subchapter headings the space after the number becomes a tab, so a second line starts under the text, not under the number (Q3).
- **0.16** Captions on their own lines: a source after a line break inside a caption becomes its own line in the source style, and an image at the start of a caption's paragraph becomes its own figure paragraph. They look the same; the list of figures then shows only the caption, not its source.
- **0.17** Caption label bold, caption text regular (Q10); table header rows bold (Q12).
- **0.18** Link styling (blue, underlined) removed in the print versions — the words stay; in the e-book links stay clickable (Q22).
- **0.19** An empty spacer line of fixed height before each chapter, in print and e-book — it puts the chapter title 0.12 of a page down (LibreOffice ignores space before a paragraph at the top of a page).
- **0.20** Stray spaces or tabs at the very start or end of a paragraph removed (typos; the word-for-word checks ignore whitespace, 2026-11-30).
- **0.21** A trailing colon on a heading removed — in the heading itself and so in the table of contents (2026-11-30, Marijke). The one text change the tool makes; every removal is shown in its own "Content changes" box at the top of the report.

### 1. Text — content identical

- **1.1 Word sequence** [gate] — the full visible text equals the original word for word, generated content excluded. The first differences are shown with their location.
- **1.2 Characters** [gate] — exact characters:
  - **1.2.1** punctuation and quote marks („ “ » « ‚ ‘);
  - **1.2.2** dashes and hyphens (– — -), including non-breaking and soft hyphens already in the original;
  - **1.2.3** spaces: double spaces, non-breaking spaces, tabs;
  - **1.2.4** symbols and special characters (€ % § × ≈ → and the like);
  - **1.2.5** no autocorrect or smart-quote changes.
- **1.3 Counts** [gate]:
  - **1.3.1** word count, total;
  - **1.3.2** word count per chapter;
  - **1.3.3** character count with and without spaces.
- **1.4 Numbers** [gate] — every number (digits, decimals, thousands separators, percentages, amounts, years) in the same order, as its own sequence, so a changed figure in a calculation cannot hide in a long text diff.
- **1.5 Paragraph order** [gate] — the same paragraphs in the same order: none merged, split or moved (allowed changes excepted).
- **1.6 Hidden content** [gate]:
  - **1.6.1** no hidden text in the outputs;
  - **1.6.2** no comments or tracked changes in the outputs;
  - **1.6.3** any comments, tracked changes or hidden text in the original are reported, never silently accepted or dropped.
- **1.7 Text in boxes and shapes** [gate] — text inside text boxes, shapes and diagrams identical.
- **1.8 Equations** [gate] — the same number of Word equations, each identical.
- **1.9 Existing fields** [gate] — fields already in the original (dates, page references, …) show the same result; none starts updating to something else.
- **1.10 Content controls and bookmarks** [gate] — preserved with their text.
- **1.11 Original headers and footers** [gate] — any text in the original's headers and footers is kept or reported, never silently dropped.
- **1.12 No added breaks or hyphens** [gate] — no hard hyphens, soft hyphens or line breaks inserted (hyphenation is automatic only).

### 2. Emphasis and characters

- **2.1 Italic** [gate] — every italic stretch in the original is italic in the output, on exactly the same characters; no new italic.
- **2.2 Bold** [gate] — the same for bold outside headings; no new bold except through heading styles.
- **2.3 Underline and strikethrough** [gate] — preserved.
- **2.4 Superscript and subscript** [gate] — preserved (footnote marks, units like m², powers in formulas).
- **2.5 Capitals and small caps** [gate] — capitals formatting and small caps preserved.
- **2.6 Colour and highlighting** — preserved, and reported for the colour / black-and-white choice.
- **2.7 Symbol and equation fonts** [gate] — characters set in a symbol font (Symbol, Wingdings, …) and equations (Cambria Math) keep their font; switching them to Source Sans Pro would change what is shown.
- **2.8 Glyph coverage** — every character used in the text exists in Source Sans Pro, in each face used (regular, italic, bold, bold italic). A missing one would show in another font or as a box.

### 3. Structure and headings

- **3.1 Heading decisions** — every heading is listed with its level and how it was decided:
  - **3.1.1** by rule — all signals agree (size, bold, numbering);
  - **3.1.2** answered by the user — signals were mixed, so the tool asked [person];
  - **3.1.3** uncertain — not yet answered. Formatting does not run while any heading is uncertain.
- **3.2 Heading text** [gate] — identical to the original line, typed numbers included.
- **3.3 Numbering logic**:
  - **3.3.1** numbered headings match their level (1 → chapter, 1.1 → subchapter, …);
  - **3.3.2** gaps or duplicates (1.1, 1.2, 1.4) are used as a signal for possibly missed headings (3.4) — never reported as errors in the text (brief §2);
  - **3.3.3** no skipped levels.
- **3.4 Possibly missed headings** [person] — short bold or enlarged lines that did not become headings are listed for review.
- **3.5 Two-line headings** — a heading split over two paragraphs in the original is reported; the 8 pt space comes only after the whole heading (client spec).
- **3.6 Chapter count** — the same as in the approved outline.
- **3.7 Book-part order** [gate] — all existing book parts in their original order and unchanged (title page, imprint, ISBN, copyright lines character for character).
- **3.8 Clean headings** — no empty headings; no headings inside tables or text boxes.

### 4. Table of contents and lists of figures and tables

- **4.1 Table of contents** — entries equal the headings (same text, order and levels), to the agreed depth.
- **4.2 List of figures** — entries equal the figure captions.
- **4.3 List of tables** — entries equal the table captions.
- **4.4 Up to date** — all three are fields set to update when the document opens; page numbers filled in where a renderer ran [renderer].
- **4.5 Placement and titles** — where agreed, with the agreed titles.
- **4.6 E-book** — entries are clickable and show no page numbers **[ebook]**.
- **4.7 Typed table of contents** — the typed table of contents in the original is compared with the detected headings: the same titles character for character, the same order, the same numbering. Every difference is listed (a heading missing from the typed list, an entry without a heading, different wording); nothing is corrected.

### 5. Lists

- **5.1 Items** [gate] — the same list items, order and nesting.
- **5.2 Numbering** [gate] — the displayed numbers equal the original numbers, including restarts.
- **5.3 Consistency** — the same kind of element (definition, example, bullet list) always has the same style.

### 6. Images and charts

- **6.1 Count** [gate] — the same number of images and charts.
- **6.2 Same files** [gate] — each image binary identical to the original, unless swapped on purpose (0.10).
- **6.3 Position** [gate] — each image sits between the same paragraphs as in the original.
- **6.4 No distortion** [gate] — aspect ratio and cropping unchanged.
- **6.5 Fits**:
  - **6.5.1** inside the text area, width and height **[print]**;
  - **6.5.2** at most the screen width **[ebook]**.
- **6.6 Resolution** — effective dpi at the placed size; a warning below 300 dpi **[print]**.
- **6.7 Embedded** — every image is stored in the file, none only linked to a file elsewhere.
- **6.8 No recompression** — Word's "compress pictures" is switched off in the outputs, so saving in Word never lowers image quality.
- **6.9 Not clipped** — paragraphs that hold an image or equation have no exact line spacing (exact spacing cuts them off).
- **6.10 Anchoring** — floating images stay anchored to the same paragraph **[print]**; images are inline **[ebook]**.
- **6.11 Alt text** [gate] — existing alt text unchanged; none added.
- **6.12 Other objects** [gate] — ink drawings, shapes, diagrams, embedded charts (with their data) and embedded objects counted and preserved.
- **6.13 Legibility** [person] — images placed much smaller than their own size (below half) are listed for review: small text in charts may become unreadable (brief §7).
- **6.14 Colour** — colour images and charts are listed when the book is printed in black-and-white **[print]** (brief §7).

### 7. Captions and numbering

- **7.1 One caption each** — every figure and table has exactly one caption next to it; ones without are listed.
- **7.2 Caption text** [gate] — identical to the original, apart from the number turned into a field (0.7).
- **7.3 Figure numbering** — follows the agreed scheme (per chapter, e.g. 3.1, 3.2 …, or 1…n through the book — Q9), without gaps.
- **7.4 Table numbering** — continuous, separately from figures.
- **7.5 Number conflicts** [person] — every place where an automatic number would differ from the typed one is listed; that item stays unnumbered until the user decides (brief §2).
- **7.6 Labels** — differing labels ("Abb." vs "Abbildung") are reported only where they would split the numbering or the list of figures — a technical conflict, never a remark on the text (brief §2); the text is never changed.
- **7.7 Caption position** — captions above vs below are reported if inconsistent, never moved.
- **7.8 In-text references** — references like "siehe Abbildung 3" match the new numbers; mismatches are listed, the text never changed (brief §6).

### 8. Tables

- **8.1 Count** [gate] — the same number of tables.
- **8.2 Shape** [gate] — rows × columns and merged cells unchanged.
- **8.3 Cell content** [gate] — every cell's text identical, numbers included (sections 1 and 2 also run on cells).
- **8.4 Header row** — marked to repeat on every page the table runs over **[print]**.
- **8.5 Fits**:
  - **8.5.1** within the text width **[print]**;
  - **8.5.2** tables too wide or complex for small screens reported **[ebook]**.
- **8.6 Rows** — no row split across two pages **[print]**.
- **8.7 Nested tables** — reported.
- **8.8 Uniform style** — all tables use the same table style (brief §7).

### 9. Footnotes and endnotes

- **9.1 Count** [gate] — the same number of footnotes and endnotes.
- **9.2 Text** [gate] — each note's text identical.
- **9.3 Position** [gate] — each reference mark sits after the same word as in the original.
- **9.4 Numbering** — continuous, without gaps.

### 10. Links and references

- **10.1 Hyperlinks** [gate] — same count, same addresses, same link text — except links removed with the client's OK (0.12).
- **10.2 Reachable** [network] — external links answer; optional.
- **10.3 Internal references** — no broken bookmarks; no "Error! Reference source not found" / "Fehler! Verweisquelle konnte nicht gefunden werden".
- **10.4 Bookmark targets** — every internal link and table-of-contents entry points to an existing bookmark.

### 11. Print layout [print]

- **11.1 Page size** — 15.24 × 22.86 cm in every section.
- **11.2 Margins** — inside 1.40, outside 1.15, top 1.25, bottom 1.45 cm; mirrored; no gutter.
- **11.3 Fonts**:
  - **11.3.1** all text in Source Sans Pro, apart from symbol fonts (2.7); any other font listed with where;
  - **11.3.2** fonts set explicitly, not through the document theme (a theme change would otherwise change them);
  - **11.3.3** fonts embedded in the file (KDP asks for embedded fonts).
- **11.4 Specified styles** (client spec):
  - **11.4.1** chapter headings 18 pt;
  - **11.4.2** numbered subchapters 14 pt, 8 pt after the whole heading;
  - **11.4.3** unnumbered subheadings and example titles 12 pt bold, no space before the following text;
  - **11.4.4** body paragraphs 8 pt after.
- **11.5 Other styles** — body text, footnotes, captions, table text and list spacing match the book's settings.
- **11.6 Keeping together**:
  - **11.6.1** keep-with-next on every heading;
  - **11.6.2** keep-lines-together on headings (a two-line heading never splits);
  - **11.6.3** widow and orphan control on body text.
- **11.7 Leftover manual formatting** — font, size or spacing set by hand that overrides the styles is listed.
- **11.8 Spacing** — no empty paragraphs used as spacing, except the agreed space between chapters and the title page's own layout (0.3).
- **11.9 Pages**:
  - **11.9.1** page numbers present, none on the title and imprint pages;
  - **11.9.2** odd pages on the right;
  - **11.9.3** the chapter-start rule applied;
  - **11.9.4** blank pages, if any, carry no page number or header.
- **11.10 Headers and footers** — as agreed.
- **11.11 Hyphenation** — automatic hyphenation on, in the book's language.
- **11.12 Compatibility** — the files are in current Word format, not compatibility mode (that changes the layout).
- **11.13 Paperback vs hardcover** — the two files differ only where intended.

### 12. Rendered pages [print] [renderer]

- **12.1 Page count** — per version.
- **12.2 KDP inside margin** — at least KDP's minimum for that page count.
- **12.3 Page breaks** — no heading at the bottom of a page; no lone first or last lines.
- **12.4 Blank space** — no unintended blank pages or large gaps.
- **12.5 Nothing cut off or overlapping** — no image, table or text outside the margins; no objects overlapping text (brief §10).
- **12.6 Fonts** — no font substituted while rendering.
- **12.7 Previews** — page images saved, for anyone who wants to look; optional, internal only, never delivered (brief §1).

LibreOffice lays pages out slightly differently from Word, so 12.1–12.6 are a close estimate for the DOCX files; for the print PDFs (F11) they are exact, because those PDFs are made by LibreOffice itself.

### 13. E-book [ebook]

- **13.1 No print elements** — no page numbers, headers or footers.
- **13.2 Clean paragraphs** — no manual line breaks, no empty paragraphs (the title page excepted, 0.3), no tabs used for indentation.
- **13.3 Links** — table of contents entries and internal references are clickable; external links use a valid address (http, https, mailto).
- **13.4 Images** — inline, sized relative to the screen.
- **13.5 No text boxes** — text boxes and floating shapes reported.
- **13.6 Heading order** — real heading styles, no skipped levels, original reading order.
- **13.7 Page-number references** — page references (fields, or typed ones like "Seite 12") are reported; the text is never changed (brief §6).
- **13.8 No print page setup** — no mirrored or print margins.
- **13.9 Reader's choice** — no forced font size or family on body text beyond the styles, so the reader's own settings work (brief §9).

### 14. File integrity and delivery

- **14.1 Original unchanged** [gate] — the original file is byte-identical before and after the run.
- **14.2 Valid files** — each output:
  - **14.2.1** parses without errors;
  - **14.2.2** has every internal reference to images and parts resolving;
  - **14.2.3** lists every part's content type;
  - **14.2.4** has unique drawing and bookmark IDs (duplicates make Word show a repair prompt).
- **14.3 Checker coverage** — every kind of element in the original is one the checker understands; anything it doesn't is listed as "not checked", never skipped silently.
- **14.4 Reproducible** — tool version, settings and the original's checksum recorded; running twice gives the same output.
- **14.5 File names** — as agreed.
- **14.6 What goes out** — every file that goes out, with name, size, checksum and (print) page count.
- **14.7 Delivery complete** — the files, the report, the settings file, the tool version and the page counts are all present (F9); the book files are DOCX — no book PDF or EPUB in this phase (brief §1, §11); the report is a PDF.
- **14.8 Delivery gate** — if any [gate] check fails, nothing goes out.

### 15. Formatting consistency — reported in the analysis

Inconsistencies in the *formatting* are reported (inconsistencies in the *content* are not — brief §2).

- **15.1 Headings per level** — same font, size, weight, alignment and spacing; differences listed (e.g. three chapter titles at 20 pt instead of 18 pt).
- **15.2 Captions** — same font, size, bold/italic, alignment and position; differences listed.
- **15.3 Body text** — same font, size, line spacing and alignment.
- **15.4 Lists** — same bullet, indent and spacing.
- **15.5 Tables** — same borders, header formatting and text size.
- **15.6 Footnotes** — same font and size.
- **15.7 Bold and italic differences** [person] — where one element is bold or italic and its siblings are not (one caption bold, the others not), it is listed and a person decides; never changed automatically, because bold and italic are protected (brief §2).
- **15.8 After formatting** — every element of one kind looks the same: one style per kind, no manual formatting left (see 11.7).
- **15.9 Quote blocks** — every coloured attribution line sits directly under its italic quote: nothing in between, no blank line above it (2026-11-30, Marijke).
- **15.10 List blocks** — list items are spaced by the style alone: no stray direct spacing between the items of a list (2026-11-30, Marijke).
- **15.11 Heading space** — the space above every subchapter and subheading is exactly the style's own, the same everywhere: the paragraph before it carries space-after 0 (2026-11-30, Marijke).

### 16. Manual changes carried over (F13)

- **16.1 Tag** — every output carries the invisible tag (book, round, version); an uploaded file without a tag is treated as a new manuscript version.
- **16.2 Found** — every difference between the uploaded file and the file the tool delivered is found and listed, text and layout.
- **16.3 Everywhere** — each carried-over text change is in all three new files.
- **16.4 Nothing else** — apart from the listed manual changes, the new version still matches the original (all [gate] checks run against the original plus those changes).
- **16.5 Asked, not guessed** [person] — a change the tool can't carry over automatically is listed and asked about.

### The report — one PDF per delivery (F9)

Layout revised 2026-11-30 (Marijke): the report leads with what the controller
needs, the details follow on their own pages.

1. **Results overview** (page 1) — the verdict (ready to send or not), the key
   findings with counts (e.g. "13 images below 300 dpi", "22 headings chosen by
   the tool"), the outcome per file (passed / failed / not run, with what
   failed named), and the files that go out with their page counts (14.6).
2. **The findings in detail** (own page) — everything the overview counted,
   item by item: every tool-chosen heading with its reason, every image below
   300 dpi with its dpi, every image without a caption, every other failed
   check with its full item list.
3. **Checks with details** (own page) — the result of every check per file,
   failed and not run first, with details and locations; preceded by the
   changes made on purpose, with counts (section 0; manual changes by the
   user under their own heading, F13).
4. **Appendix** — the full heading table (how sure the tool is of each — 3.1),
   the analysis findings (F3: inventory, formatting inconsistencies, the typed
   table of contents compared with the headings, image advice), and the
   settings and tool version used for this delivery.
