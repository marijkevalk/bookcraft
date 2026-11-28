"""Unit tests for the book backup.

Run: uv run --no-project --with pytest python -m pytest deploy
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path

import pytest

import backup


def _book(root: Path, name: str = "b1") -> Path:
    book = root / name
    (book / "original").mkdir(parents=True)
    f = book / "original" / "v001-x.docx"
    f.write_bytes(b"manuscript")
    digest = hashlib.sha256(b"manuscript").hexdigest()
    (book / "original" / "versions.json").write_text(
        json.dumps([{"file": f.name, "sha256": digest}])
    )
    (book / "settings.yml").write_text("profile: default\n")
    return book


class FakeRemote:
    """A local folder standing in for the rclone remote 'r:'."""

    def __init__(self, base: Path) -> None:
        self.base = base

    def path(self, remote: str) -> Path:
        return self.base / remote.split(":", 1)[1]

    def __call__(self, argv: list[str]) -> str:
        cmd = argv[0]
        if cmd == "copy":
            src, dst = argv[1], argv[2]
            s = self.path(src) if ":" in src else Path(src)
            d = self.path(dst) if ":" in dst else Path(dst)
            shutil.copytree(s, d, dirs_exist_ok=True)
            return ""
        if cmd == "lsf":
            p = self.path(argv[-1])
            return (
                "\n".join(f"{x.name}/" for x in sorted(p.iterdir()) if x.is_dir())
                if p.exists()
                else ""
            )
        if cmd == "purge":
            shutil.rmtree(self.path(argv[1]))
            return ""
        raise AssertionError(argv)


def test_keep_set_7_daily_4_weekly_12_monthly() -> None:
    days = [
        (dt.date(2026, 11, 28) - dt.timedelta(days=i)).isoformat() for i in range(400)
    ]
    keep = backup.keep_set(days)
    assert all(d in keep for d in days[:7])
    assert len(keep) <= 7 + 4 + 12
    assert "2026-10-31" in keep  # last day of October is a monthly keeper


def test_backup_then_restore_test(tmp_path: Path) -> None:
    books = tmp_path / "books"
    _book(books)
    remote = FakeRemote(tmp_path / "remote")
    msg = backup.backup(books, "r:", remote, today=dt.date(2026, 11, 28))
    assert "1 book project" in msg
    assert (tmp_path / "remote" / "2026-11-28" / "b1" / "settings.yml").exists()
    assert "every original intact" in backup.restore_test("r:", remote)


def test_restore_test_catches_a_damaged_original(tmp_path: Path) -> None:
    books = tmp_path / "books"
    _book(books)
    remote = FakeRemote(tmp_path / "remote")
    backup.backup(books, "r:", remote, today=dt.date(2026, 11, 28))
    damaged = tmp_path / "remote" / "2026-11-28" / "b1" / "original" / "v001-x.docx"
    damaged.write_bytes(b"something else")
    with pytest.raises(backup.BackupError, match="checksum differs"):
        backup.restore_test("r:", remote)


def test_backup_prunes_old_snapshots(tmp_path: Path) -> None:
    books = tmp_path / "books"
    _book(books)
    remote = FakeRemote(tmp_path / "remote")
    for i in range(10):
        backup.backup(
            books, "r:", remote, today=dt.date(2026, 11, 1) + dt.timedelta(days=i)
        )
    left = sorted(p.name for p in (tmp_path / "remote").iterdir())
    assert len(left) < 10 and left[-1] == "2026-11-10"


def test_missing_remote_setting_fails_loud(tmp_path: Path) -> None:
    books = tmp_path / "books"
    _book(books)
    with pytest.raises(backup.BackupError, match="not set"):
        backup.backup(books, "", FakeRemote(tmp_path))


def test_load_env_reads_only_its_own_keys(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "OTHER_SECRET=nope\nBOOKCRAFT_BOOKS_BACKUP_REMOTE=x:\n"
        "RCLONE_CONFIG_BOOKCRAFT_BOOKS_CRYPT_TYPE=crypt\n"
    )
    assert backup.load_env(env) == {
        "BOOKCRAFT_BOOKS_BACKUP_REMOTE": "x:",
        "RCLONE_CONFIG_BOOKCRAFT_BOOKS_CRYPT_TYPE": "crypt",
    }
