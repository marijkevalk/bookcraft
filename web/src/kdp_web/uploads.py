"""Upload safety (PRD O5): only real .docx files without macros, with a size
limit; book names are plain."""

from __future__ import annotations

import io
import re
import zipfile

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".tif", ".tiff")


def book_name(raw: str) -> str | None:
    """A safe folder name: lowercase letters, digits and dashes."""
    name = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")[:60]
    return name if NAME.match(name) else None


def check_docx(filename: str, data: bytes, max_mb: int) -> str | None:
    """Why the file can't be used, or None."""
    if not filename.lower().endswith(".docx"):
        return "only Word files (.docx) can be uploaded"
    if len(data) > max_mb * 1024 * 1024:
        return f"the file is larger than {max_mb} MB"
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            if z.testzip() is not None:
                return "the file is damaged"
            types = z.read("[Content_Types].xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError):
        return "this is not a Word document"
    if "word/document.xml" not in names:
        return "this is not a Word document"
    if any(n.lower().endswith("vbaproject.bin") for n in names) or "macroEnabled" in types:
        return "files with macros are not accepted"
    return None


def check_image(filename: str, data: bytes, max_mb: int) -> str | None:
    if not filename.lower().endswith(IMAGE_TYPES):
        return "images must be PNG, JPEG or TIFF"
    if len(data) > max_mb * 1024 * 1024:
        return f"the image is larger than {max_mb} MB"
    magic = data[:4]
    if not (
        magic.startswith(b"\x89PNG")
        or magic.startswith(b"\xff\xd8")
        or magic in (b"II*\x00", b"MM\x00*")
    ):
        return "this is not an image file"
    return None
