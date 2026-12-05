"""Rule-based structure detection (PRD F4) — no AI.

Every heading gets a kind and says how it was decided: by rule (all signals
agree), answered by the user, or uncertain (the tool asks instead of
guessing). Sizes are judged relative to the body text, so the rules fit any
book. Heading text is never changed.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from book_susanne.docxread import Doc, Para

KINDS = ("chapter", "part", "subchapter", "subheading", "text")
LEVEL = {"chapter": 1, "part": 1, "subchapter": 2, "subheading": 3}

_N1 = re.compile(r"^\d+\.(\s|$)")
_N2 = re.compile(r"^\d+\.\d+\.?(\s|$)")
_N3 = re.compile(r"^\d+\.\d+\.\d+")


def norm(text: str) -> str:
    """Comparison form: Unicode NFC, whitespace collapsed, trailing colon kept."""
    return " ".join(unicodedata.normalize("NFC", text).split())


@dataclass
class Heading:
    idx: int
    text: str
    kind: str  # chapter | part | subchapter | subheading
    how: str  # rule | answered | uncertain
    reason: str = ""
    key: str = ""
    size: float = 0.0
    bold: bool = False

    @property
    def level(self) -> int:
        return LEVEL.get(self.kind, 0)


@dataclass
class Caption:
    idx: int
    kind: str  # figure | table
    label: str
    number: str | None  # None: a caption without a number ("Abbildung: …")
    text: str


@dataclass
class Structure:
    body_size: float
    title_lines: list[int] = field(default_factory=list)
    front_labels: list[int] = field(default_factory=list)
    toc_title: int | None = None
    toc_entries: list[int] = field(default_factory=list)
    headings: list[Heading] = field(default_factory=list)
    captions: list[Caption] = field(default_factory=list)
    first_chapter: int | None = None
    source_lines: list[int] = field(default_factory=list)
    plain: list[Heading] = field(default_factory=list)  # uncertain lines kept as text
    lead_ins: list[int] = field(default_factory=list)  # bold one-line tussenkopjes

    @property
    def uncertain(self) -> list[Heading]:
        return [h for h in self.headings if h.how == "uncertain"] + self.plain

    def kinds(self) -> Counter[str]:
        return Counter(h.kind for h in self.headings)


def body_size(doc: Doc) -> float:
    sizes: Counter[float] = Counter()
    for p in doc.paragraphs:
        if len(p.text.strip()) > 80:
            sizes.update(p.sizes)
    return sizes.most_common(1)[0][0] if sizes else doc.default_size


def caption_regex(labels: dict[str, Any]) -> dict[str, re.Pattern[str]]:
    out = {}
    for kind in ("figure", "table"):
        words = "|".join(re.escape(w) for w in labels.get(kind, []))
        out[kind] = re.compile(
            # "Abbildung 3.1: …" — or "Abbildung: …" (no number, then a colon is required)
            # The separator is required, so a sentence like "Abbildung 3.1 zeigt …"
            # is not a caption. A caption may carry its source after a line break.
            rf"^(?P<label>{words})(?:\s*(?P<num>\d+(?:\.\d+)*)\s*(?:[:\-–—]|\.(?!\d))|\s*:)\s*(?P<text>.*)$",
            re.S,
        )
    return out


def answer_keys(doc: Doc) -> dict[int, str]:
    """A stable key per paragraph for saved answers: its text (+#n if repeated).

    Text, not position, so answers survive a newer manuscript version where
    paragraphs moved.
    """
    seen: Counter[str] = Counter()
    keys = {}
    for p in doc.paragraphs:
        t = norm(p.text)
        if not t:
            continue
        seen[t] += 1
        keys[p.idx] = t if seen[t] == 1 else f"{t}#{seen[t]}"
    return keys


def _classify(p: Para, b: float, front: bool, numbered_only: bool = False) -> tuple[str, str, str]:
    """(kind, how, reason) for one paragraph — the rules."""
    t = norm(p.text)
    big, mid, plus = p.size >= b * 1.4, p.size >= b * 1.2, p.size >= b * 1.05
    # Numbered or enlarged titles can run over two lines; a bold line at body
    # size that long is a sentence.
    limit = 200 if (plus or _N1.match(t) or _N2.match(t)) else 100
    short = len(t) <= limit and "\n" not in p.text.strip()
    if not t or not short or p.list_item or p.in_table:
        return "text", "rule", ""
    style = p.style.lower()
    m = re.match(r"^(heading|überschrift)\s*(\d)", style)
    if m:
        level = int(m.group(2))
        kind = "chapter" if level == 1 else ("subchapter" if level == 2 else "subheading")
        return kind, "rule", f"style {p.style}"
    if _N2.match(t) and not _N3.match(t):
        if p.bold and mid and not big:
            return "subchapter", "rule", ""
        if p.bold or mid:
            return (
                "subchapter",
                "uncertain",
                (
                    f"numbered like a subchapter, but {p.size:g} pt"
                    f"{' bold' if p.bold else ', not bold'}"
                    f" (subchapters are about {b * 1.27:.0f} pt bold)"
                ),
            )
        return "text", "rule", ""
    if _N3.match(t):
        if p.bold:
            return "subheading", "rule", ""
        return "text", "rule", ""
    if _N1.match(t):
        if p.bold and big:
            return "chapter", "rule", ""
        if p.bold and plus:
            return (
                "chapter",
                "uncertain",
                (f"numbered like a chapter, but only {p.size:g} pt — smaller than a chapter title"),
            )
        if big:
            return (
                "chapter",
                "uncertain",
                "numbered like a chapter and large, but not bold",
            )
        return "text", "rule", ""
    # unnumbered
    if p.bold and big:
        if numbered_only and not front:
            # this book numbers its headings: a large unnumbered bold line in
            # the body is probably a part (glossary, thanks) but shows as a
            # pick. In the front matter (title page, dedication) it stays a
            # certain front title — numbering never applies there.
            return (
                "part",
                "uncertain",
                "unnumbered but large — a part like the glossary, or emphasised text?",
            )
        return "part", "rule", ""
    if front:
        return "text", "rule", ""
    if numbered_only and p.bold:
        # this book numbers all its headings (detection.numbered_headings_only):
        # an unnumbered bold line below part size stays text, correctable
        return (
            "text",
            "uncertain",
            "unnumbered — this book's headings all carry numbers; kept as text",
        )
    if p.bold and mid:
        return (
            "subheading",
            "uncertain",
            (f"bold, {p.size:g} pt, no number — a part, a subchapter or a subheading?"),
        )
    if p.bold and plus:
        if t.endswith(":"):
            return (
                "subheading",
                "uncertain",
                "bold like a subheading, but ends with a colon — a label?",
            )
        if p.italic:
            return (
                "text",
                "uncertain",
                "bold and italic — an emphasised line (a quote or letter) keeps its look",
            )
        return "subheading", "rule", ""
    if p.bold:
        # When unsure between a subheading and an emphasised sentence, the safe
        # pick keeps the manuscript's look: a sentence (ends in a full stop, a
        # formula, italic, or long) stays text; a short title-like line is a
        # subheading. A wrong "text" pick looks exactly like the manuscript; a
        # wrong "subheading" pick visibly changes it (2026-11-30, critical).
        sentence = (
            p.italic or "=" in t or t.rstrip('“”"»«').endswith((".", "…", "!")) or len(t) > 80
        )
        if sentence:
            return (
                "text",
                "uncertain",
                (
                    f"bold at body size ({p.size:g} pt), reads like an emphasised "
                    "sentence — kept as it is"
                ),
            )
        return (
            "subheading",
            "uncertain",
            (f"bold at body size ({p.size:g} pt) — a subheading or an emphasised sentence?"),
        )
    return "text", "rule", ""


def quote_spans(t: str, min_len: int = 20) -> list[tuple[int, int]]:
    """Citation spans: a \u201e...\u201c pair whose content reads as a sentence —
    it ends in sentence punctuation before the closing quote and is at least
    `min_len` characters. A quoted term, title or translation does not
    (2026-12-04, the author's wish: citations in quotes are always italic)."""
    spans = []
    i = 0
    while True:
        a = t.find("\u201e", i)
        if a < 0:
            break
        b = t.find("\u201c", a + 1)
        if b < 0:
            break
        content = t[a + 1 : b].rstrip()
        ref = re.search(r"(Kapitel|Abschnitt)\s+[\d.]+\s*$", t[:a])
        if ref is None and len(content) >= min_len and content.endswith((".", "!", "?", "\u2026")):
            # a quoted chapter title after "Kapitel 6.2" is a reference
            spans.append((a, b + 1))
        i = b + 1
    return spans


def lead_in_text(t: str, bold: bool) -> bool:
    """A tussenkopje (2026-12-02, Marijke): a bold one-liner judged by its
    ending - a question, a colon or no punctuation announces a section; a full
    stop, an exclamation or a formula stays text. An UNBOLDED line counts only
    as a short fragment (at most six words) ending in a colon or question mark
    ("Hier ein Beispiel:"), never as a full sentence ("... erklaert Julia
    Bernhardt:")."""
    if not t or "=" in t:
        return False
    if re.match(r"[A-Z\u00c4\u00d6\u00dc][\w-]* \d+:", t):
        # a labelled kopje ("Risiko 1: ...") whatever its ending or weight
        return len(t) <= 160
    end = t.rstrip('\u201c\u201d"\u00bb\u00ab')[-1:]
    if not bold:
        return end in "?:" and not t[:1].isdigit() and len(t.split()) <= 6 and len(t) <= 60
    if "?" in t:
        # a bold question announces a section, even with an answer behind it
        # ("Was wird konkret vorbereitet? Die Firma durchleuchtet sich selbst!")
        return len(t) <= 160
    if end in ".!\u2026":
        return False
    if end == ":":
        return len(t) <= 160
    return len(t) <= 80


def _is_lead_in(p: Para, b: float, t: str) -> bool:
    if p.italic or p.list_item or p.in_table or not t:
        return False
    if "\n" in p.text.strip() or p.size > b * 1.2:
        return False
    return lead_in_text(t, p.bold)


def _is_source_line(t: str, labels: dict[str, Any], p: Para, body: float) -> bool:
    """The line right under a caption that names a source ("… Quelle: …") or is
    set smaller than the body text ("Eigene Darstellung", 8 pt)."""
    if len(t) > 600:
        return False
    names = any(re.search(rf"\b{re.escape(w)}\s*:", t) for w in labels.get("source_line", []))
    return names or (0 < p.size < body - 0.25 and not p.bold)


def detect(
    doc: Doc,
    labels: dict[str, Any],
    answers: dict[str, str],
    detection: dict[str, Any] | None = None,
) -> Structure:
    b = body_size(doc)
    st = Structure(body_size=b)
    paras = [p for p in doc.paragraphs if not p.empty]
    keys = answer_keys(doc)
    caps = caption_regex(labels)
    toc_words = {norm(w).lower() for w in labels.get("toc", [])}
    numbered_only = bool((detection or {}).get("numbered_headings_only"))

    # Title page: leading large lines before anything else.
    i = 0
    while i < len(paras) and paras[i].size >= b * 1.4 and not paras[i].bold:
        st.title_lines.append(paras[i].idx)
        i += 1

    # Typed table of contents: from its title until the real first chapter,
    # which repeats the first entry.
    for j, p in enumerate(paras):
        if norm(p.text).rstrip(":").lower() in toc_words:
            st.toc_title = p.idx
            entries = []
            first = None
            for q in paras[j + 1 :]:
                t = norm(q.text)
                # a Word field TOC writes "1. Titel<tab>7": strip the trailing
                # page number when comparing, so the real chapter heading still
                # ends the scan (2026-12-04)
                bare = re.sub(r"[\s\u00a0]+\d+$", "", t)
                if first is not None and t == first:
                    break
                if first is None:
                    first = bare or t
                entries.append(q.idx)
                if len(entries) > 400:
                    break
            st.toc_entries = entries
            break
    skip = set(st.title_lines) | set(st.toc_entries) | {st.toc_title}
    toc_texts = {norm(p.text) for p in paras if p.idx in set(st.toc_entries)}

    front = True
    after_caption = False  # the previous non-empty paragraph was a caption
    for p in paras:
        if p.idx in skip:
            continue
        t = norm(p.text)
        cap = None
        for kind, rx in caps.items():
            m = rx.match(t)
            if m and len(t) <= 1200:
                # the caption's own text stops at a line break; a source may follow
                head = rx.match(norm(p.text.split("\n")[0]))
                text = head.group("text") if head else m.group("text")
                cap = Caption(p.idx, kind, m.group("label"), m.group("num"), text)
                break
        if cap:
            st.captions.append(cap)
            after_caption = True
            continue
        if after_caption and _is_source_line(t, labels, p, b):
            st.source_lines.append(p.idx)
            after_caption = False
            continue
        after_caption = False
        kind, how, reason = _classify(p, b, front, numbered_only)
        if kind == "part" and how == "uncertain" and t in toc_texts:
            # the author listed it in the typed table of contents — certain
            kind, how, reason = "part", "rule", "listed in the typed table of contents"
        key = keys.get(p.idx, t)
        if key in answers and answers[key] in KINDS:
            kind, how, reason = answers[key], "answered", ""
        if kind == "text":
            if not front and how != "answered" and _is_lead_in(p, b, t):
                # positively recognised: a tussenkopje, not a pick
                st.lead_ins.append(p.idx)
            elif how == "uncertain":
                # kept as text, but listed with the tool's picks so a wrong
                # call can still be corrected
                st.plain.append(Heading(p.idx, t, kind, how, reason, key, p.size, p.bold))
            if front and p.bold and len(t) <= 100:
                st.front_labels.append(p.idx)
            continue
        # The front matter ends at the first certain chapter, or at the first
        # part after the typed table of contents.
        chapter_starts = kind == "chapter" and how != "uncertain"
        part_starts = kind == "part" and st.toc_title is not None and p.idx > st.toc_title
        if front and (chapter_starts or part_starts):
            front = False
            st.first_chapter = p.idx
        st.headings.append(Heading(p.idx, t, kind, how, reason, key, p.size, p.bold))
    return st


_BREAK_CLOSERS = ".!?…:;“”\"'’»«)"
_BREAK_OPENERS = "(„€$"


def _join_break(before: str, after: str) -> str | None:
    """How to treat a manual line break: " " joins with a space, "" joins
    directly (a word divided at the line end), None keeps the break.

    Deliberate breaks end on finished text (sentence punctuation, a closing
    quote) or a header-like word; the author's stray breaks sit mid-sentence:
    the text before the break ends on a lowercase word or a digit
    (2026-12-04)."""
    b = before.rstrip()
    a = after.lstrip()
    if not b or not a:
        return None
    if b[-1] in _BREAK_CLOSERS:
        return None
    if b[-1] == "-" and len(b) > 1 and b[-2].islower() and a[:1].islower():
        return ""
    if b[-1] == ",":
        return " "  # a comma never ends a sentence or a header line
    last = b.split()[-1]
    if last[:1].islower() or last[:1].isdigit():
        return " "
    return None


def join_soft_breaks(text: str, break_italics: list[bool] | None = None) -> str:
    """Apply _join_break to every manual line break in a paragraph's text.
    A break inside an italic run (a quote's or letter's display break) is
    kept regardless; every decision looks at the original text."""
    parts = text.split("\n")
    if len(parts) == 1:
        return text
    hows: list[str | None] = []
    for i in range(len(parts) - 1):
        how: str | None = None
        if not (break_italics and i < len(break_italics) and break_italics[i]):
            how = _join_break("\n".join(parts[: i + 1]), "\n".join(parts[i + 1 :]))
        hows.append(how)
    out = parts[0]
    for how, nxt in zip(hows, parts[1:], strict=True):
        if how is None:
            out += "\n" + nxt
        else:
            out = out.rstrip() + how + nxt.lstrip()
    return out
