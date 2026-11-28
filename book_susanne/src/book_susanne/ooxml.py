"""Small OOXML helpers for the formatter: schema order, fields, bookmarks, runs.

Word is strict about the order of child elements in paragraph and run
properties; a wrong order can trigger its "unreadable content" repair prompt.
`normalize_order` puts them back in the schema sequence.
"""

from __future__ import annotations

import copy
from typing import Any

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

PPR_ORDER = [
    "pStyle",
    "keepNext",
    "keepLines",
    "pageBreakBefore",
    "framePr",
    "widowControl",
    "numPr",
    "suppressLineNumbers",
    "pBdr",
    "shd",
    "tabs",
    "suppressAutoHyphens",
    "kinsoku",
    "wordWrap",
    "overflowPunct",
    "topLinePunct",
    "autoSpaceDE",
    "autoSpaceDN",
    "bidi",
    "adjustRightInd",
    "snapToGrid",
    "spacing",
    "ind",
    "contextualSpacing",
    "mirrorIndents",
    "suppressOverlap",
    "jc",
    "textDirection",
    "textAlignment",
    "textboxTightWrap",
    "outlineLvl",
    "divId",
    "cnfStyle",
    "rPr",
    "sectPr",
    "pPrChange",
]
RPR_ORDER = [
    "rStyle",
    "rFonts",
    "b",
    "bCs",
    "i",
    "iCs",
    "caps",
    "smallCaps",
    "strike",
    "dstrike",
    "outline",
    "shadow",
    "emboss",
    "imprint",
    "noProof",
    "snapToGrid",
    "vanish",
    "webHidden",
    "color",
    "spacing",
    "w",
    "kern",
    "position",
    "sz",
    "szCs",
    "highlight",
    "u",
    "effect",
    "bdr",
    "shd",
    "fitText",
    "vertAlign",
    "rtl",
    "cs",
    "em",
    "lang",
    "eastAsianLayout",
    "specVanish",
    "oMath",
    "rPrChange",
]
SECTPR_ORDER = [
    "headerReference",
    "footerReference",
    "footnotePr",
    "endnotePr",
    "type",
    "pgSz",
    "pgMar",
    "paperSrc",
    "pgBorders",
    "lnNumType",
    "pgNumType",
    "cols",
    "formProt",
    "vAlign",
    "noEndnote",
    "titlePg",
    "textDirection",
    "bidi",
    "rtlGutter",
    "docGrid",
    "printerSettings",
    "sectPrChange",
]
SETTINGS_ORDER = [
    "writeProtection",
    "view",
    "zoom",
    "removePersonalInformation",
    "removeDateAndTime",
    "doNotDisplayPageBoundaries",
    "displayBackgroundShape",
    "printPostScriptOverText",
    "printFractionalCharacterWidth",
    "printFormsData",
    "embedTrueTypeFonts",
    "embedSystemFonts",
    "saveSubsetFonts",
    "saveFormsData",
    "mirrorMargins",
    "alignBordersAndEdges",
    "bordersDoNotSurroundHeader",
    "bordersDoNotSurroundFooter",
    "gutterAtTop",
    "hideSpellingErrors",
    "hideGrammaticalErrors",
    "activeWritingStyle",
    "proofState",
    "formsDesign",
    "attachedTemplate",
    "linkStyles",
    "stylePaneFormatFilter",
    "stylePaneSortMethod",
    "documentType",
    "mailMerge",
    "revisionView",
    "trackRevisions",
    "doNotTrackMoves",
    "doNotTrackFormatting",
    "documentProtection",
    "autoFormatOverride",
    "styleLockTheme",
    "styleLockQFSet",
    "defaultTabStop",
    "autoHyphenation",
    "consecutiveHyphenLimit",
    "hyphenationZone",
    "doNotHyphenateCaps",
    "showEnvelope",
    "summaryLength",
    "clickAndTypeStyle",
    "defaultTableStyle",
    "evenAndOddHeaders",
    "bookFoldRevPrinting",
    "bookFoldPrinting",
    "bookFoldPrintingSheets",
    "drawingGridHorizontalSpacing",
    "drawingGridVerticalSpacing",
    "displayHorizontalDrawingGridEvery",
    "displayVerticalDrawingGridEvery",
    "doNotUseMarginsForDrawingGridOrigin",
    "drawingGridHorizontalOrigin",
    "drawingGridVerticalOrigin",
    "doNotShadeFormData",
    "noPunctuationKerning",
    "characterSpacingControl",
    "printTwoOnOne",
    "strictFirstAndLastChars",
    "noLineBreaksAfter",
    "noLineBreaksBefore",
    "savePreviewPicture",
    "doNotValidateAgainstSchema",
    "saveInvalidXml",
    "ignoreMixedContent",
    "alwaysShowPlaceholderText",
    "doNotDemarcateInvalidXml",
    "saveXmlDataOnly",
    "useXSLTWhenSaving",
    "saveThroughXslt",
    "showXMLTags",
    "alwaysMergeEmptyNamespace",
    "updateFields",
    "hdrShapeDefaults",
    "footnotePr",
    "endnotePr",
    "compat",
    "docVars",
    "rsids",
    "mathPr",
    "attachedSchema",
    "themeFontLang",
    "clrSchemeMapping",
    "doNotIncludeSubdocsInStats",
    "doNotAutoCompressPictures",
    "forceUpgrade",
    "captions",
    "readModeInkLockDown",
    "smartTagType",
    "schemaLibrary",
    "shapeDefaults",
    "doNotEmbedSmartTags",
    "decimalSymbol",
    "listSeparator",
]


def _local(el: Any) -> str:
    tag = str(el.tag)
    return tag.split("}", 1)[1] if "}" in tag else tag


def sort_children(el: Any, order: list[str]) -> None:
    """Put known children in schema order; unknown ones keep their place at the end."""
    pos = {name: n for n, name in enumerate(order)}
    kids = list(el)
    known = sorted((k for k in kids if _local(k) in pos), key=lambda k: pos[_local(k)])
    unknown = [k for k in kids if _local(k) not in pos]
    for k in kids:
        el.remove(k)
    for k in known + unknown:
        el.append(k)


def normalize_order(root: Any) -> None:
    for el in root.iter(qn("w:pPr")):
        sort_children(el, PPR_ORDER)
    for el in root.iter(qn("w:rPr")):
        sort_children(el, RPR_ORDER)
    for el in root.iter(qn("w:sectPr")):
        sort_children(el, SECTPR_ORDER)


def child(parent: Any, tag: str, order: list[str] | None = None, **attrs: str) -> Any:
    """Get or create a child element; set attributes (w: prefixed names)."""
    el = parent.find(qn(tag))
    if el is None:
        el = OxmlElement(tag)
        parent.append(el)
        if order:
            sort_children(parent, order)
    for k, v in attrs.items():
        el.set(qn(f"w:{k}"), v)
    return el


def remove_children(parent: Any, *tags: str) -> None:
    for tag in tags:
        for el in parent.findall(qn(tag)):
            parent.remove(el)


def ppr(p: Any) -> Any:
    el = p.find(qn("w:pPr"))
    if el is None:
        el = OxmlElement("w:pPr")
        p.insert(0, el)
    return el


def rpr(r: Any) -> Any:
    el = r.find(qn("w:rPr"))
    if el is None:
        el = OxmlElement("w:rPr")
        r.insert(0, el)
    return el


def run(text: str, props: Any = None) -> Any:
    r = OxmlElement("w:r")
    if props is not None:
        r.append(copy.deepcopy(props))
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def field_runs(instr: str, result: str, props: Any = None) -> list[Any]:
    """A complex field: begin, instruction, separate, result, end."""
    out = []
    for kind in ("begin",):
        r = OxmlElement("w:r")
        if props is not None:
            r.append(copy.deepcopy(props))
        fc = OxmlElement("w:fldChar")
        fc.set(qn("w:fldCharType"), kind)
        r.append(fc)
        out.append(r)
    r = OxmlElement("w:r")
    if props is not None:
        r.append(copy.deepcopy(props))
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r.append(it)
    out.append(r)
    for kind in ("separate",):
        r = OxmlElement("w:r")
        if props is not None:
            r.append(copy.deepcopy(props))
        fc = OxmlElement("w:fldChar")
        fc.set(qn("w:fldCharType"), kind)
        r.append(fc)
        out.append(r)
    out.append(run(result, props))
    r = OxmlElement("w:r")
    if props is not None:
        r.append(copy.deepcopy(props))
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), "end")
    r.append(fc)
    out.append(r)
    return out


def fld_char(kind: str) -> Any:
    r = OxmlElement("w:r")
    fc = OxmlElement("w:fldChar")
    fc.set(qn("w:fldCharType"), kind)
    r.append(fc)
    return r


def instr_run(instr: str) -> Any:
    r = OxmlElement("w:r")
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r.append(it)
    return r


def split_run(r: Any, offset: int) -> Any:
    """Split a text run at `offset` characters; returns the new second run.

    Only for runs made of one or more w:t (the caller checks)."""
    text = "".join(t.text or "" for t in r.findall(qn("w:t")))
    first, second = text[:offset], text[offset:]
    for t in r.findall(qn("w:t")):
        r.remove(t)
    t1 = OxmlElement("w:t")
    t1.set(qn("xml:space"), "preserve")
    t1.text = first
    r.append(t1)
    r2 = copy.deepcopy(r)
    for t in r2.findall(qn("w:t")):
        t.text = second
    r.addnext(r2)
    return r2


def plain_text_run(r: Any) -> bool:
    """A run holding only properties and text (safe to split)."""
    return all(_local(c) in ("rPr", "t") for c in r)


def bookmark(p: Any, name: str, bid: int) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bid))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bid))
    pp = p.find(qn("w:pPr"))
    if pp is not None:
        pp.addnext(start)
    else:
        p.insert(0, start)
    p.append(end)
