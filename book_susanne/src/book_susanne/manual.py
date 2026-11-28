"""Manual changes carried over (PRD F13). The user may edit a delivered file in
Word and upload it again: the tool finds every difference with the file it
delivered, lists it in plain words, and carries the text changes it can place
without guessing into a new manuscript version — so all three files get them.
Everything else is listed for the user to decide (16.5)."""

from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.ns import qn

from book_susanne import docxread
from book_susanne.checker import generated
from book_susanne.structure import norm

KIND_FILES = {
    "structure-preview": "Structure_Preview.docx",
    "paperback": "Paperback_Formatted.docx",
    "hardcover": "Hardcover_Formatted.docx",
    "ebook": "Ebook_Formatted.docx",
}
PAIRED = 0.6  # how alike an edited paragraph must stay to count as the same one


@dataclass
class Change:
    id: str  # T1, T2 … (text), L1 … (layout)
    kind: str  # text | layout
    where: str  # the chapter or section it is in
    what: str  # in plain words
    old: str  # the paragraph as delivered
    new: str  # the paragraph as uploaded
    carried: bool = False
    note: str = ""
    props: dict[str, list[Any]] = field(default_factory=dict)  # layout: name → [old, new]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def read_tag(docx: Path) -> tuple[str, str, str] | None:
    """(book, round, kind) from the invisible tag (16.1), or None."""
    ident = Document(str(docx)).core_properties.identifier or ""
    parts = ident.split("|")
    if len(parts) == 4 and parts[0] == "book-susanne" and parts[3] in KIND_FILES:
        return parts[1], parts[2], parts[3]
    return None


def _paragraphs(path: Path) -> list[docxread.Para]:
    return [
        p
        for p in docxread.read(path).all_paragraphs()
        if p.text.strip() and not generated(p) and not p.style.lower().startswith("bs gen")
    ]


def _look(p: docxread.Para) -> dict[str, Any]:
    """What a paragraph looks like, as far as a hand edit can change it."""
    return {
        "style": p.style,
        "size": round(p.size, 1),
        "alignment": p.align or "",
        "bold": p.bold,
        "italic": p.italic,
        "font": p.font or "",
    }


def _short(text: str, n: int = 60) -> str:
    t = norm(text)
    return t if len(t) <= n else t[: n - 1] + "…"


def _word_change(old: str, new: str) -> str:
    a, b = old.split(), new.split()
    parts = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "replace":
            parts.append(f"“{' '.join(a[i1:i2])}” → “{' '.join(b[j1:j2])}”")
        elif op == "delete":
            parts.append(f"“{' '.join(a[i1:i2])}” removed")
        elif op == "insert":
            parts.append(f"“{' '.join(b[j1:j2])}” added")
    return "; ".join(parts[:4]) + (" …" if len(parts) > 4 else "")


def find_changes(delivered: Path, uploaded: Path) -> list[Change]:
    """Every difference between the file the tool delivered and the upload
    (16.2): paragraph text first, then the look of paragraphs that kept their text."""
    a, b = _paragraphs(delivered), _paragraphs(uploaded)
    ta, tb = [norm(p.text) for p in a], [norm(p.text) for p in b]
    changes: list[Change] = []
    section = ""

    def where(p: docxread.Para) -> str:
        nonlocal section
        if p.style.lower().startswith(("heading", "überschrift")):
            section = _short(p.text, 50)
        return section or "front matter"

    def add(
        kind: str, w: str, what: str, old: str, new: str, props: dict[str, list[Any]] | None = None
    ) -> None:
        n = sum(1 for c in changes if c.kind == kind) + 1
        changes.append(Change(f"{kind[0].upper()}{n}", kind, w, what, old, new, props=props or {}))

    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if op == "equal":
            for x, y in zip(a[i1:i2], b[j1:j2], strict=True):
                w = where(x)
                la, lb = _look(x), _look(y)
                props = {k: [la[k], lb[k]] for k in la if la[k] != lb[k]}
                if props:
                    diff = ", ".join(f"{k} {o!s} → {n!s}" for k, (o, n) in props.items())
                    props["_style"] = [la["style"], lb["style"]]  # context, not a change
                    add("layout", w, f"“{_short(x.text)}”: {diff}", x.text, y.text, props)
            continue
        # inside a changed block, pair paragraphs by how alike they are — never
        # by position (a paragraph added before an edited one is not its edit)
        k = j1
        for n in range(i1, i2):
            x = a[n]
            scores = [
                (difflib.SequenceMatcher(None, ta[n], tb[jj], autojunk=False).ratio(), jj)
                for jj in range(k, j2)
            ]
            best = max(scores, default=(0.0, -1))
            if best[0] < PAIRED:
                add("text", where(x), f"paragraph removed: “{_short(x.text)}”", x.text, "")
                continue
            for y in b[k : best[1]]:
                add("text", where(x), f"paragraph added: “{_short(y.text)}”", "", y.text)
            y = b[best[1]]
            add("text", where(x), _word_change(x.text, y.text), x.text, y.text)
            k = best[1] + 1
        for y in b[k:j2]:
            add(
                "text",
                section or "front matter",
                f"paragraph added: “{_short(y.text)}”",
                "",
                y.text,
            )
    return changes


# --- carrying text changes into a new manuscript version ----------------------


def _char_map(p: Any) -> tuple[str, list[tuple[Any, int] | None]]:
    """A paragraph's text with whitespace collapsed, and for each character the
    w:t element and offset it comes from (None for a break or tab)."""
    chars: list[tuple[str, tuple[Any, int] | None]] = []
    for r in p.iter(qn("w:r")):
        if next(x for x in r.iterancestors() if x.tag in (qn("w:p"), qn("w:del"))) is not p:
            continue
        for c in r:
            if c.tag == qn("w:t"):
                chars += [(ch, (c, i)) for i, ch in enumerate(c.text or "")]
            elif c.tag in (qn("w:br"), qn("w:tab"), qn("w:cr")):
                chars.append((" ", None))
    text, where = "", []
    for ch, src in chars:
        if ch.isspace():
            if text.endswith(" ") or not text:
                continue
            ch = " "
        text += ch
        where.append(src)
    while text.endswith(" "):
        text, where = text[:-1], where[:-1]
    return text, where


def _apply(p: Any, old: str, new: str) -> str | None:
    """Edit paragraph `p` (whose text is `old`, whitespace collapsed) so it reads
    `new`, inside one piece of formatting; returns why not, or None when done."""
    text, where = _char_map(p)
    if text != old:
        return "the paragraph in the manuscript reads differently"
    s = 0
    while s < min(len(old), len(new)) and old[s] == new[s]:
        s += 1
    e = 0
    while e < min(len(old), len(new)) - s and old[-1 - e] == new[-1 - e]:
        e += 1
    old_mid, new_mid = old[s : len(old) - e], new[s : len(new) - e]
    span = where[s : len(old) - e]
    if any(x is None for x in span):
        return "the change crosses a line break or tab"
    elements = {id(x[0]) for x in span if x is not None}
    if len(elements) > 1:
        return "the change spans differently formatted text"
    if span:
        t_el, start = span[0][0], span[0][1]  # type: ignore[index]
        end = span[-1][1] + 1  # type: ignore[index]
        if t_el.text[start:end] != old_mid:
            return "the text could not be lined up exactly"
    else:  # a pure insertion: next to the character before it
        anchor = where[s - 1] if s > 0 else (where[0] if where else None)
        if anchor is None:
            return "no text to anchor the insertion to"
        t_el = anchor[0]
        start = end = anchor[1] + 1 if s > 0 else anchor[1]
    t_el.text = t_el.text[:start] + new_mid + t_el.text[end:]
    t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return None


def carry(changes: list[Change], manuscript: Path, out: Path) -> int:
    """Write the manuscript with every text change that can be placed without
    guessing; mark each change carried or not (with why). Returns how many."""
    doc = Document(str(manuscript))
    body_ps = list(doc.element.body.iter(qn("w:p")))
    texts = [_char_map(p)[0] for p in body_ps]
    done = 0
    for c in changes:
        if c.kind != "text":
            _layout_change(c)
            continue
        if not c.old:
            c.note = "a new paragraph: add it to the manuscript where it belongs"
            continue
        hits = [k for k, t in enumerate(texts) if t == norm(c.old)]
        if len(hits) != 1:
            c.note = (
                "this paragraph is not in the manuscript in the same words"
                if not hits
                else f"this paragraph is in the manuscript {len(hits)} times"
            )
            continue
        p = body_ps[hits[0]]
        if not c.new:
            p.getparent().remove(p)
            texts[hits[0]] = "\0removed"
            c.carried = True
            done += 1
            continue
        why = _apply(p, norm(c.old), norm(c.new))
        if why:
            c.note = why
            continue
        texts[hits[0]] = _char_map(p)[0]
        c.carried = True
        done += 1
    if done:
        doc.save(str(out))
    return done


# --- layout changes: a heading answer, or a setting the user picks --------------

DROPPED = "dropped"
HEADING_KIND = {"heading 1": "chapter", "heading 2": "subchapter", "heading 3": "subheading"}
SETTABLE = ("size", "alignment")  # bold, italic: emphasis is content; the font is the spec's
STYLE_ROLE = {  # paragraph style → the layout section its size belongs to
    "normal": ("body", "size_pt"),
    "heading 1": ("chapter", "size_pt"),
    "heading 2": ("subchapter", "size_pt"),
    "heading 3": ("subheading", "size_pt"),
    "caption": ("caption", "size_pt"),
    "bs source": ("caption", "source_size_pt"),
    "bs table text": ("table", "size_pt"),
    "bs sources": ("sources", "size_pt"),
}


def heading_answer(c: Change) -> str | None:
    """A paragraph made a heading in Word (or made text again): the answer the
    heading detection takes from now on."""
    style = c.props.get("style")
    if not style:
        return None
    old, new = (str(v).lower() for v in style)
    if new in HEADING_KIND:
        return HEADING_KIND[new]
    if old in HEADING_KIND and new in ("normal", "standard"):
        return "text"
    return None


def _layout_change(c: Change) -> None:
    answer = heading_answer(c)
    if answer:
        c.carried = True
        c.note = f"now {'normal text' if answer == 'text' else 'a ' + answer}"
        return
    if any(k in c.props for k in SETTABLE):
        c.note = (
            f"keep it: book-susanne keep-layout {c.id} here (only this paragraph) or "
            f"{c.id} kind (every paragraph of this kind) — or drop-layout {c.id}"
        )
        return
    c.note = "bold, italic and the font are not changed by hand — make it in the manuscript"


def setting_for(c: Change, scope: str) -> tuple[str, Any]:
    """('here', {text, size, alignment}) or ('kind', overrides) for a kept change."""
    keep = {k: c.props[k][1] for k in SETTABLE if k in c.props}
    if scope == "here":
        return "here", {"text": norm(c.old), **keep}
    role = STYLE_ROLE.get(str(c.props.get("_style", [""])[0]).lower())
    if role is None or "size" not in keep:
        raise ValueError(
            "only a size can be set for every paragraph of a kind (and only for body text, "
            "headings, captions, sources and tables) — keep it here instead"
        )
    section, key = role
    return "kind", {section: {key: float(keep["size"])}}


def summary(changes: list[Change]) -> list[str]:
    """Plain words for the report and the command line."""
    out = []
    for c in changes:
        if c.carried:
            state = "carried over" + (f" — {c.note}" if c.note else "")
        elif c.note.startswith(DROPPED):
            state = c.note
        else:
            state = f"needs you — {c.note}"
        out.append(f"{c.id} ({c.where}): {c.what} — {state}")
    return out


def copy_for_upload(src: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    n = len([p for p in folder.iterdir() if p.is_file()]) + 1
    target = folder / f"{n:03d}-{re.sub(r'[^A-Za-z0-9_.-]', '_', src.name)}"
    target.write_bytes(src.read_bytes())
    return target


__all__ = ["Change", "carry", "copy_for_upload", "find_changes", "read_tag", "summary"]


def checks(book_root: Path, entries: list[dict[str, Any]], outputs: list[Path]) -> list[Any]:
    """16.1–16.5 for the delivery that follows uploads (the entries not yet
    reported)."""
    from book_susanne.checker import FAILED, PASSED, Result

    tagged = [e for e in entries if e.get("from")]
    changes = [Change(**c) for e in tagged for c in e["changes"]]
    carried = [c for c in changes if c.carried and c.kind == "text" and c.new]
    open_ = [c for c in changes if not c.carried and not c.note.startswith(DROPPED)]
    missing = []
    for out in outputs:
        texts = " ".join(norm(p.text) for p in docxread.read(out).all_paragraphs())
        missing += [f"{out.name}: {c.id}" for c in carried if norm(c.new) not in texts]
    results = [
        Result(
            "16.1",
            "Tag",
            PASSED,
            False,
            "; ".join(
                f"{e['upload']}: {e['from']}"
                if e.get("from")
                else f"{e['upload']}: no tag — taken as a new manuscript version"
                for e in entries
            ),
        ),
        Result("16.2", "Found", PASSED, False, f"{len(changes)} change(s) found and listed"),
        Result(
            "16.3",
            "Everywhere",
            FAILED if missing else PASSED,
            False,
            f"{len(carried)} carried text change(s) in every file" if not missing else "missing",
            missing[:8],
        ),
    ]
    extra: list[str] = []
    for e in tagged:
        if e.get("version") and e.get("previous"):
            new = book_root / "original" / e["version"]
            old = book_root / "original" / e["previous"]
            found = {(norm(c.old), norm(c.new)) for c in find_changes(old, new) if c.kind == "text"}
            want = {
                (norm(c.old), norm(c.new))
                for c in (Change(**d) for d in e["changes"])
                if c.carried and c.kind == "text"
            }
            extra += [f"{o[:40]} → {n[:40]}" for o, n in found - want]
    results.append(
        Result(
            "16.4",
            "Nothing else",
            FAILED if extra else PASSED,
            True,
            "the new manuscript version differs from the previous one only by the carried changes"
            if not extra
            else f"{len(extra)} other difference(s) in the new version",
            extra[:8],
        )
    )
    results.append(
        Result(
            "16.5",
            "Asked, not guessed",
            FAILED if open_ else PASSED,
            False,
            f"{len(open_)} change(s) need you — listed on page 1" if open_ else "nothing open",
            [f"{c.id}: {c.what[:80]} — {c.note}" for c in open_[:8]],
        )
    )
    return results
