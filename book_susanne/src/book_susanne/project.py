"""A book project (PRD F1): one folder per book, outside the release folder (O1).

    <book>/
      original/v001-<name>.docx   read-only copies, one per manuscript version
      original/versions.json      checksum of every version
      settings.yml                profile, overrides, answers, approvals (F2)
      rounds/round-001/ …         every run writes a new round; nothing is overwritten

The originals are never modified: the tool works on copies, and every run
checks that the original is still byte-identical (Appendix A, 14.1).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from book_susanne import revisions

BOOKS_ROOT = Path(os.environ.get("BOOK_SUSANNE_BOOKS", "/srv/bookcraft/books"))
_VERSION_RE = re.compile(r"^v(\d{3})-.+\.docx$")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_profile(name: str = "default_profile") -> dict[str, Any]:
    if name == "default":  # older settings files use the profile's old name
        name = "default_profile"
    text = (resources.files("book_susanne.profiles") / f"{name}.yml").read_text()
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError(f"profile {name!r} is not a mapping")
    return data


def deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class ProjectError(RuntimeError):
    pass


@dataclass
class Book:
    root: Path

    @property
    def settings_path(self) -> Path:
        return self.root / "settings.yml"

    @property
    def versions_path(self) -> Path:
        return self.root / "original" / "versions.json"

    def settings(self) -> dict[str, Any]:
        data = yaml.safe_load(self.settings_path.read_text()) or {}
        if not isinstance(data, dict):
            raise ProjectError("settings.yml is not a mapping")
        return data

    def save_settings(self, data: dict[str, Any]) -> None:
        self.settings_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))

    def layout(self) -> dict[str, Any]:
        """The profile with this book's overrides applied (F2)."""
        s = self.settings()
        layout = deep_merge(
            load_profile(s.get("profile", "default_profile")), s.get("overrides") or {}
        )
        if s.get("language"):
            layout["language"] = s["language"]
        layout["manual_layout"] = list(s.get("layout_here") or [])  # F13, kept "only here"
        return layout

    def answers(self) -> dict[str, str]:
        heads = (self.settings().get("answers") or {}).get("headings") or {}
        return {str(k): str(v) for k, v in heads.items()}

    def versions(self) -> list[dict[str, str]]:
        if not self.versions_path.exists():
            return []
        data = json.loads(self.versions_path.read_text())
        return list(data)

    def manuscript(self) -> Path:
        """The newest manuscript version."""
        versions = self.versions()
        if not versions:
            raise ProjectError(f"no manuscript in {self.root / 'original'}")
        return self.root / "original" / versions[-1]["file"]

    def verify_originals(self) -> None:
        """Every original is still byte-identical to when it was added (14.1)."""
        for v in self.versions():
            path = self.root / "original" / v["file"]
            if sha256(path) != v["sha256"]:
                raise ProjectError(f"original {v['file']} has changed — stopping")

    def swaps(self) -> dict[str, Path]:
        """Images the client delivered (F7): original image sha256 → file."""
        out: dict[str, Path] = {}
        for item in self.settings().get("image_swaps") or []:
            path = self.root / item["file"]
            if sha256(path) != item["sha256"]:
                raise ProjectError(f"delivered image {item['file']} has changed — stopping")
            out[item["original_sha"]] = path
        return out

    def add_image(self, original_sha: str, image: Path) -> Path:
        """Keep a delivered image file in the project, read-only, under a name
        that never collides."""
        folder = self.root / "images"
        folder.mkdir(parents=True, exist_ok=True)
        n = len(list(folder.iterdir())) + 1
        target = folder / f"{n:03d}-{original_sha[:8]}-{image.name}"
        shutil.copy2(image, target)
        target.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        return target

    def add_version(self, manuscript: Path) -> Path:
        """Copy a (newer) manuscript in as the next version, read-only."""
        if manuscript.suffix.lower() != ".docx":
            raise ProjectError("only .docx manuscripts are accepted")
        versions = self.versions()
        n = len(versions) + 1
        bare = re.sub(r"^v\d{3}-", "", manuscript.name)  # a file taken from another book
        target = self.root / "original" / f"v{n:03d}-{bare}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(manuscript, target)
        # unaccepted Word revisions hold two truths at once: the stored
        # original is the document as Word shows it (2026-12-04)
        accepted = revisions.accept_tracked_changes(target)
        target.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        entry: dict[str, Any] = {"file": target.name, "sha256": sha256(target)}
        if accepted:
            entry["accepted_changes"] = accepted
        versions.append(entry)
        self.versions_path.write_text(json.dumps(versions, indent=2) + "\n")
        return target

    def new_round(self) -> Path:
        rounds = self.root / "rounds"
        rounds.mkdir(parents=True, exist_ok=True)
        numbers = [
            int(p.name.split("-")[1])
            for p in rounds.iterdir()
            if p.is_dir() and re.fullmatch(r"round-\d{3}", p.name)
        ]
        path = rounds / f"round-{max(numbers, default=0) + 1:03d}"
        path.mkdir()
        return path


def init_book(
    manuscript: Path,
    book_dir: Path,
    profile: str = "default_profile",
    language: str | None = None,
) -> Book:
    """Create a book project from a manuscript."""
    if book_dir.exists() and any(book_dir.iterdir()):
        raise ProjectError(f"{book_dir} already exists and is not empty")
    load_profile(profile)  # fail early on an unknown profile
    book = Book(book_dir)
    book_dir.mkdir(parents=True, exist_ok=True)
    book.add_version(manuscript)
    settings: dict[str, Any] = {
        "profile": profile,
        "language": language or load_profile(profile).get("language", "de-DE"),
        "overrides": {},
        "answers": {"headings": {}},
        "approvals": {},
    }
    book.save_settings(settings)
    return book
