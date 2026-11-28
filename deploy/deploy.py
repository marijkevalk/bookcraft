#!/usr/bin/env python3
"""Automatic deploy for bookcraft (book_susanne PRD, T3).

Run every few minutes by an Opus routine. Takes the newest ``master`` commit
whose CI passed, builds it into its own release folder, smoke-tests it, then
points ``/srv/bookcraft/current`` at it. If the check after the switch fails,
it switches straight back. Never deploys from the work folder; the server pulls
from GitHub and GitHub never gets access to the server.

Layout under ROOT (default /srv/bookcraft):
    repo.git/            bare mirror of GitHub
    releases/<sha>/      one folder per deployed commit
    current -> releases/<sha>
    state/               deploy.lock, jobs.lock, failed.json

Live jobs (format-book) hold a shared lock on state/jobs.lock; the switch takes
it exclusively, so nobody gets a new version in the middle of a job.

Usage:
    deploy.py             one deploy cycle (what the routine runs)
    deploy.py --status    show what is live
    deploy.py --rollback  point current back at the previous release
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

REPO = "marijkevalk/bookcraft"
REPO_URL = f"https://github.com/{REPO}.git"
ROOT = Path(os.environ.get("BOOKCRAFT_ROOT", "/srv/bookcraft"))
WRAPPER = Path("/srv/book-formatter/format-book.sh")
OPUS = Path("/root/opus")
APPS = ("romans", "book_susanne", "web")
WEB_SERVICE = "kdp-web.service"
# Chromium for the report PDFs lives where the web page's own user can read it.
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/opt/ms-playwright")
KEEP = 5
JOB_WAIT_SEC = 600
SMOKE_TIMEOUT_SEC = 900


def log(msg: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


def run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    """Run a command; on failure the error carries the end of its output."""
    res = subprocess.run(cmd, check=False, text=True, capture_output=True, cwd=cwd)
    if res.returncode != 0:
        tail = (res.stderr or res.stdout or "").strip()[-1500:]
        raise RuntimeError(f"{' '.join(cmd[:8])} exited {res.returncode}: {tail}")
    return res


# --- pure decisions (unit-tested) -------------------------------------------


def ci_status(runs: list[dict[str, object]]) -> str:
    """'success' | 'pending' | 'failure' for the CI workflow runs of one commit.

    No CI run yet counts as pending (CI may not have started). The newest run
    decides, so a re-run that passes supersedes an earlier failure.
    """
    ci = [r for r in runs if r.get("name") == "CI"]
    if not ci:
        return "pending"
    newest = max(ci, key=lambda r: str(r.get("created_at", "")))
    if newest.get("status") != "completed":
        return "pending"
    return "success" if newest.get("conclusion") == "success" else "failure"


def to_prune(
    releases: list[str], current: str | None, previous: str | None, keep: int = KEEP
) -> list[str]:
    """Releases to delete: all but the newest ``keep``, never current or previous.

    ``releases`` is ordered oldest → newest.
    """
    protected = {current, previous}
    newest = set(releases[-keep:])
    return [r for r in releases if r not in newest and r not in protected]


# --- filesystem -------------------------------------------------------------


def current_release(root: Path = ROOT) -> str | None:
    link = root / "current"
    return Path(os.readlink(link)).name if link.is_symlink() else None


def switch(root: Path, sha: str) -> None:
    """Point root/current at releases/<sha> atomically; the web page (if it is
    installed and running) restarts on the new release."""
    tmp = root / "current.new"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    tmp.symlink_to(Path("releases") / sha)
    os.replace(tmp, root / "current")
    if root == ROOT and shutil.which("systemctl"):
        subprocess.run(
            ["systemctl", "try-restart", WEB_SERVICE], check=False, capture_output=True
        )


def releases_oldest_first(root: Path = ROOT) -> list[str]:
    rel = root / "releases"
    if not rel.is_dir():
        return []
    done = [p for p in rel.iterdir() if (p / ".deploy-ok").exists()]
    return [p.name for p in sorted(done, key=lambda p: p.stat().st_mtime)]


def read_state(root: Path = ROOT) -> dict[str, str]:
    path = root / "state" / "state.json"
    return json.loads(path.read_text()) if path.exists() else {}


def write_state(data: dict[str, str], root: Path = ROOT) -> None:
    path = root / "state" / "state.json"
    path.write_text(json.dumps(data, indent=2) + "\n")


@contextmanager
def flock(path: Path, exclusive: bool, wait_sec: float) -> Iterator[bool]:
    """Yield True when the lock is held, False if it couldn't be had in time."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh:
        mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        deadline = time.monotonic() + wait_sec
        while True:
            try:
                fcntl.flock(fh, mode | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    yield False
                    return
                time.sleep(5)
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# --- steps ------------------------------------------------------------------


def fetch_master(root: Path) -> str:
    mirror = root / "repo.git"
    if not mirror.exists():
        run(["git", "clone", "-q", "--bare", REPO_URL, str(mirror)])
    run(
        [
            "git",
            "--git-dir",
            str(mirror),
            "fetch",
            "-q",
            "origin",
            "+refs/heads/master:refs/heads/master",
        ]
    )
    return run(["git", "--git-dir", str(mirror), "rev-parse", "master"]).stdout.strip()


def fetch_ci_runs(sha: str) -> list[dict[str, object]]:
    out = run(["gh", "api", f"repos/{REPO}/actions/runs?head_sha={sha}"]).stdout
    runs = json.loads(out).get("workflow_runs", [])
    return [r for r in runs if isinstance(r, dict)]


def build(root: Path, sha: str) -> Path:
    """Build releases/<sha> in place.

    Built where it will run: a Python environment cannot be moved afterwards
    (its commands keep the old path), so there is no build-then-rename. The
    .deploy-ok marker, written last, says the release is complete.
    """
    final = root / "releases" / sha
    if (final / ".deploy-ok").exists():
        return final
    shutil.rmtree(final, ignore_errors=True)
    final.mkdir(parents=True)
    archive = subprocess.Popen(
        ["git", "--git-dir", str(root / "repo.git"), "archive", sha],
        stdout=subprocess.PIPE,
    )
    subprocess.run(["tar", "-x", "-C", str(final)], stdin=archive.stdout, check=True)
    if archive.wait() != 0:
        raise RuntimeError("git archive failed")
    for app in APPS:
        if (final / app / "pyproject.toml").exists():
            run(["uv", "sync", "--frozen", "--no-progress", "-q"], cwd=final / app)
        if (final / app / ".venv" / "bin" / "playwright").exists():
            # report PDFs: Chromium in a shared place the web page's user can read
            browser = ["playwright", "install", "chromium"]
            run(["uv", "run", "--no-sync", "--no-progress", *browser], cwd=final / app)
    (final / ".deploy-ok").write_text(f"{sha}\n{datetime.now().isoformat()}\n")
    return final


def smoke(release: Path) -> None:
    """Run the real format-book path against the new release with a test book."""
    if os.environ.get("DEPLOY_FAIL_SMOKE"):
        raise RuntimeError("smoke test forced to fail (DEPLOY_FAIL_SMOKE)")
    fixtures = release / "romans" / "tests" / "fixtures"
    tar_in = subprocess.run(
        [
            "tar",
            "-czf",
            "-",
            "-C",
            str(fixtures),
            "book_author_A.docx",
            "book_metadata.txt",
        ],
        check=True,
        capture_output=True,
    ).stdout
    env = {**os.environ, "BOOKCRAFT_ROMANS_DIR": str(release / "romans")}
    res = subprocess.run(
        [str(WRAPPER)],
        input=tar_in,
        capture_output=True,
        env=env,
        timeout=SMOKE_TIMEOUT_SEC,
        check=False,
    )
    err = res.stderr.decode(errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"format-book exited {res.returncode}: {err[-500:]}")
    listing = subprocess.run(
        ["tar", "-tzf", "-"], input=res.stdout, check=True, capture_output=True
    ).stdout.decode()
    wanted = ("_formatted.docx", "_formatted_paperback.docx", "_verification.txt")
    missing = [w for w in wanted if not any(n.endswith(w) for n in listing.split())]
    if missing:
        raise RuntimeError(f"format-book returned no {', '.join(missing)}")
    if "Text mismatches:   0 /" not in err:
        raise RuntimeError("format-book verification did not report 0 text mismatches")


def smoke_book_susanne(release: Path) -> None:
    """book_susanne: the whole flow on a made-up manuscript (PDF reports)."""
    app = release / "book_susanne"
    if not (app / "pyproject.toml").exists():
        return
    work = release / ".smoke"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    try:
        ms = work / "smoke.docx"
        run(
            [
                "uv",
                "run",
                "--no-sync",
                "--no-progress",
                "python",
                "-c",
                "import sys, pathlib; from tests.conftest import make_manuscript; "
                "make_manuscript(pathlib.Path(sys.argv[1]))",
                str(ms),
            ],
            cwd=app,
        )
        book = str(work / "book")
        run(
            [
                "uv",
                "run",
                "--no-sync",
                "--no-progress",
                "book-susanne",
                "init",
                str(ms),
                "--book",
                book,
            ],
            cwd=app,
        )
        run(
            [
                "uv",
                "run",
                "--no-sync",
                "--no-progress",
                "book-susanne",
                "analyze",
                "--book",
                book,
            ],
            cwd=app,
        )
        if not (work / "book" / "rounds" / "round-001" / "report.pdf").exists():
            raise RuntimeError("book-susanne analyze wrote no PDF report")
        cli = ["uv", "run", "--no-sync", "--no-progress", "book-susanne"]
        for line, kind in (
            ("Wichtig ist dies", "text"),
            ("2.1.1 Dritte Ebene", "subchapter"),
        ):
            run([*cli, "answer", "--book", book, line, kind], cwd=app)
        run([*cli, "preview", "--book", book], cwd=app)
        out = work / "book" / "rounds" / "round-002"
        for name in ("Structure_Preview.docx", "report.pdf"):
            if not (out / name).exists():
                raise RuntimeError(f"book-susanne preview wrote no {name}")
        if (out / "NOT_READY.txt").exists():
            raise RuntimeError(
                "book-susanne preview: content checks failed on the test book"
            )
        approve = ["approve", "--book", book, "round-002", "--by", "smoke"]
        approve += ["--body", "B"]
        run([*cli, *approve], cwd=app)
        run([*cli, "format", "--book", book], cwd=app)
        out = work / "book" / "rounds" / "round-003"
        for name in ("Paperback_Formatted.docx", "Ebook_Formatted.docx", "report.pdf"):
            if not (out / name).exists():
                raise RuntimeError(f"book-susanne format wrote no {name}")
        if (out / "NOT_READY.txt").exists():
            raise RuntimeError("book-susanne format: content checks failed")
        run([*cli, "approve", "--book", book, "round-003", "--by", "smoke"], cwd=app)
        run([*cli, "print-pdf", "--book", book], cwd=app)
        out = work / "book" / "rounds" / "round-004"
        for name in ("Paperback_Print.pdf", "Hardcover_Print.pdf", "report.pdf"):
            if not (out / name).exists():
                raise RuntimeError(f"book-susanne print-pdf wrote no {name}")
        if (out / "NOT_READY.txt").exists():
            raise RuntimeError("book-susanne print-pdf: content checks failed")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def smoke_web(release: Path) -> None:
    """The web page starts: its app builds and answers the login page."""
    app = release / "web"
    if not (app / "pyproject.toml").exists():
        return
    code = (
        "import tempfile, pathlib; from fastapi.testclient import TestClient; "
        "from kdp_web.app import create_app; from kdp_web.config import Config; "
        "t = pathlib.Path(tempfile.mkdtemp()); "
        "c = Config(t, t, t / 'b', t / 'r', t / 'x.docx', t / 'l'); "
        "r = TestClient(create_app(c, start_worker=False)).get('/login'); "
        "assert r.status_code == 200, r.status_code"
    )
    run(["uv", "run", "--no-sync", "--no-progress", "python", "-c", code], cwd=app)


def post_check(release: Path) -> None:
    if os.environ.get("DEPLOY_FAIL_POST"):
        raise RuntimeError("post-switch check forced to fail (DEPLOY_FAIL_POST)")
    run(
        ["uv", "run", "--no-sync", "--no-progress", "book-formatter", "--version"],
        cwd=release / "romans",
    )


def report(title: str, body: str) -> None:
    """Best-effort note in Marijke's Opus inbox (PRD O4)."""
    if os.environ.get("DEPLOY_FAIL_SMOKE") or os.environ.get("DEPLOY_FAIL_POST"):
        title = f"TEST: {title}"
    log(f"REPORT: {title}")
    # The Opus dashboard module was renamed opsboard -> home; try both.
    for module in ("home.inbox", "opsboard.inbox"):
        try:
            subprocess.run(
                [
                    str(OPUS / ".venv/bin/python"),
                    *("-m", module, title, "--body", "-"),
                    *("--source", "bookcraft deploy", "--link", ""),
                ],
                input=body,
                text=True,
                cwd=OPUS,
                check=True,
                capture_output=True,
                env={**os.environ, "PYTHONPATH": "src/meta:src/core"},
                timeout=60,
            )
            return
        except Exception as exc:  # reporting must never break the deploy itself
            log(f"could not write the inbox note via {module}: {exc}")


# --- commands ---------------------------------------------------------------


def cycle(root: Path = ROOT) -> int:
    (root / "state").mkdir(parents=True, exist_ok=True)
    with flock(root / "state" / "deploy.lock", exclusive=True, wait_sec=0) as held:
        if not held:
            log("another deploy is running; skipping")
            return 0
        sha = fetch_master(root)
        live = current_release(root)
        state = read_state(root)
        if sha == live:
            return 0
        if state.get("failed") == sha:
            return 0  # already reported; wait for a new commit
        status = ci_status(fetch_ci_runs(sha))
        if status == "pending":
            log(f"{sha[:7]}: CI not finished yet")
            return 0
        if status == "failure":
            log(f"{sha[:7]}: CI failed; not deploying")
            write_state({**state, "failed": sha}, root)
            return 0
        log(f"{sha[:7]}: CI green; building")
        try:
            release = build(root, sha)
            smoke(release)
            smoke_book_susanne(release)
            smoke_web(release)
        except Exception as exc:
            write_state({**state, "failed": sha}, root)
            log(f"{sha[:7]}: smoke test failed: {str(exc)[-2000:]}")
            report(
                f"bookcraft deploy stopped: {sha[:7]} failed its smoke test",
                f"The new version `{sha[:7]}` of bookcraft did not pass its smoke "
                f"test, so it was **not** switched on. The live version stays "
                f"`{(live or 'none')[:7]}`.\n\nError: {exc}",
            )
            return 1
        with flock(
            root / "state" / "jobs.lock", exclusive=True, wait_sec=JOB_WAIT_SEC
        ) as free:
            if not free:
                log(f"{sha[:7]}: a job is still running; will switch next cycle")
                return 0
            switch(root, sha)
            try:
                post_check(release)
            except Exception as exc:
                if live:
                    switch(root, live)
                write_state({**state, "failed": sha}, root)
                report(
                    f"bookcraft deploy switched back: {sha[:7]} failed after switching",
                    f"The new version `{sha[:7]}` failed its check right after the "
                    f"switch, so the live version was switched straight back to "
                    f"`{(live or 'none')[:7]}`.\n\nError: {exc}",
                )
                return 1
        write_state({"live": sha, "previous": live or ""}, root)
        log(f"{sha[:7]}: live (previous {(live or 'none')[:7]})")
        for old in to_prune(releases_oldest_first(root), sha, live):
            shutil.rmtree(root / "releases" / old, ignore_errors=True)
            log(f"pruned {old[:7]}")
        return 0


def rollback(root: Path = ROOT) -> int:
    state = read_state(root)
    previous = state.get("previous")
    if not previous or not (root / "releases" / previous).exists():
        log("no previous release to roll back to")
        return 1
    with flock(
        root / "state" / "jobs.lock", exclusive=True, wait_sec=JOB_WAIT_SEC
    ) as free:
        if not free:
            log("a job is still running; try again later")
            return 1
        switch(root, previous)
    # Hold the rolled-back version: the next cycle must not redeploy it.
    held = state.get("live", "")
    write_state({"live": previous, "previous": held, "failed": held}, root)
    log(f"rolled back to {previous[:7]}; {held[:7]} stays off until a newer commit")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args(argv)
    if args.status:
        print(json.dumps({"current": current_release(), **read_state()}, indent=2))
        return 0
    if args.rollback:
        return rollback()
    return cycle()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
