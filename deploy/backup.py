#!/usr/bin/env python3
"""Nightly off-server backup of the book projects (book_susanne PRD O7).

The same way as Opus's Memoria backup: an encrypted rclone remote over a
OneDrive folder, one dated snapshot per night, pruned to the 7 newest days +
the last of each of the 4 newest weeks + the last of each of the 12 newest
months. `--restore-test` (weekly) pulls the newest snapshot back and checks
every original manuscript against its recorded checksum.

The remote and its key live in /root/opus/.env (so the secrets backup keeps
the key safe too): BOOKCRAFT_BOOKS_BACKUP_REMOTE and RCLONE_CONFIG_BOOKCRAFT_*.
Uses `rclone copy` only, never sync. Failures are reported to the Opus inbox.

Usage:
    backup.py                  one backup run (nightly routine)
    backup.py --restore-test   pull the newest snapshot back and verify it (weekly)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from pathlib import Path

BOOKS = Path(os.environ.get("BOOK_SUSANNE_BOOKS", "/srv/bookcraft/books"))
ENV_FILE = Path(os.environ.get("BOOKCRAFT_ENV_FILE", "/root/opus/.env"))
SETTING = "BOOKCRAFT_BOOKS_BACKUP_REMOTE"
KEEP_DAILY, KEEP_WEEKLY, KEEP_MONTHLY = 7, 4, 12
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

Runner = Callable[[list[str]], str]


class BackupError(RuntimeError):
    pass


def load_env(path: Path) -> dict[str, str]:
    """The backup's own settings from the env file (KEY=VALUE lines)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and (key == SETTING or key.startswith("RCLONE_CONFIG_BOOKCRAFT_")):
            out[key] = value.strip().strip("'\"")
    return out


def rclone(argv: list[str]) -> str:
    res = subprocess.run(["rclone", *argv], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise BackupError(f"rclone {argv[0]} failed: {res.stderr.strip()[-400:]}")
    return res.stdout


def join(remote: str, sub: str) -> str:
    return f"{remote}{sub}" if remote.endswith(":") else f"{remote}/{sub}"


def keep_set(names: Iterable[str]) -> set[str]:
    """Snapshot dates to keep: 7 newest + last of 4 newest ISO weeks + 12 months."""
    dates = sorted(
        (dt.date.fromisoformat(n) for n in names if _DATE_RE.match(n)), reverse=True
    )
    keep = set(dates[:KEEP_DAILY])
    weeks: dict[tuple[int, int], dt.date] = {}
    months: dict[tuple[int, int], dt.date] = {}
    for d in dates:  # newest first: the first seen per period is its last snapshot
        weeks.setdefault((d.isocalendar()[0], d.isocalendar()[1]), d)
        months.setdefault((d.year, d.month), d)
    keep.update(list(weeks.values())[:KEEP_WEEKLY])
    keep.update(list(months.values())[:KEEP_MONTHLY])
    return {d.isoformat() for d in keep}


def snapshots(remote: str, run: Runner) -> list[str]:
    out = run(["lsf", "--dirs-only", remote])
    return sorted(n.rstrip("/") for n in out.split() if _DATE_RE.match(n.rstrip("/")))


def prune(remote: str, run: Runner) -> list[str]:
    names = snapshots(remote, run)
    drop = sorted(set(names) - keep_set(names))
    for name in drop:
        run(["purge", join(remote, name)])
    return drop


def backup(books: Path, remote: str, run: Runner, today: dt.date | None = None) -> str:
    """Copy every book project into <remote>/<date>/, then prune old snapshots."""
    if not remote:
        raise BackupError(f"{SETTING} is not set")
    if not books.is_dir() or not any(books.iterdir()):
        return "no book projects yet — nothing to back up"
    date = (today or dt.date.today()).isoformat()
    run(["copy", str(books), join(remote, date)])
    dropped = prune(remote, run)
    n = sum(1 for p in books.iterdir() if p.is_dir())
    return f"book backup {date}: {n} book project(s), pruned {len(dropped)}"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(restored: Path) -> list[str]:
    """Problems in a restored snapshot; empty means every original is intact."""
    problems = []
    for book in sorted(p for p in restored.iterdir() if p.is_dir()):
        versions = book / "original" / "versions.json"
        if not versions.exists():
            problems.append(f"{book.name}: no versions.json")
            continue
        for v in json.loads(versions.read_text()):
            f = book / "original" / v["file"]
            if not f.exists():
                problems.append(f"{book.name}: {v['file']} missing")
            elif sha256(f) != v["sha256"]:
                problems.append(f"{book.name}: {v['file']} checksum differs")
        if not (book / "settings.yml").exists():
            problems.append(f"{book.name}: no settings.yml")
    return problems


def restore_test(remote: str, run: Runner) -> str:
    names = snapshots(remote, run)
    if not names:
        raise BackupError("no snapshot on the backup remote yet")
    latest = names[-1]
    with tempfile.TemporaryDirectory(prefix="bookcraft-restore-") as td:
        run(["copy", join(remote, latest), td])
        problems = verify(Path(td))
        books = sum(1 for p in Path(td).iterdir() if p.is_dir())
    if problems:
        raise BackupError(f"snapshot {latest}: " + "; ".join(problems[:10]))
    return f"restore test {latest}: {books} book project(s), every original intact"


def main(argv: list[str]) -> int:
    os.environ.update(load_env(ENV_FILE))
    remote = os.environ.get(SETTING, "").strip()
    testing = "--restore-test" in argv
    try:
        msg = restore_test(remote, rclone) if testing else backup(BOOKS, remote, rclone)
    except (BackupError, OSError, ValueError) as exc:
        what = "restore test" if testing else "backup"
        print(f"book {what} failed: {exc}", file=sys.stderr)
        sys.path.insert(0, str(Path(__file__).parent))
        from deploy import report

        report(
            f"bookcraft book {what} failed",
            f"The {what} of the book projects failed.\n\n{exc}",
        )
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
