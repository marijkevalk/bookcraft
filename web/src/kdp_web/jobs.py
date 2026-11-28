"""Long steps run one at a time in the background; the page shows their
progress. Each job holds the shared jobs lock, so a deploy never switches the
release in the middle of one (as format-book does)."""

from __future__ import annotations

import fcntl
import json
import os
import queue
import secrets
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

STEP_TIMEOUT = 30 * 60
LOG_TAIL = 6000


@dataclass
class Step:
    argv: list[str]
    cwd: str
    env: dict[str, str] = field(default_factory=dict)
    ok_codes: tuple[int, ...] = (0,)


@dataclass
class Job:
    id: str
    title: str
    link: str  # where to go when it is done
    steps: list[Step]
    status: str = "queued"  # queued | running | done | failed
    log: str = ""
    created: float = field(default_factory=time.time)
    finished: float | None = None


class Jobs:
    def __init__(self, folder: Path, lock: Path, start: bool = True) -> None:
        self.folder = folder
        self.lock = lock
        folder.mkdir(parents=True, exist_ok=True)
        self.queue: queue.Queue[str] = queue.Queue()
        for path in folder.glob("*.json"):  # what a restart interrupted
            data = json.loads(path.read_text())
            if data["status"] in ("queued", "running"):
                data["status"] = "failed"
                data["log"] += "\n(interrupted by a restart — run the step again)"
                path.write_text(json.dumps(data))
        if start:
            threading.Thread(target=self._worker, daemon=True).start()

    def submit(self, title: str, link: str, steps: list[Step]) -> str:
        job = Job(secrets.token_hex(6), title, link, steps)
        self._save(job)
        self.queue.put(job.id)
        return job.id

    def get(self, job_id: str) -> dict[str, object] | None:
        if not job_id.isalnum():
            return None
        path = self.folder / f"{job_id}.json"
        return json.loads(path.read_text()) if path.exists() else None

    def _save(self, job: Job) -> None:
        tmp = self.folder / f".{job.id}.tmp"
        tmp.write_text(json.dumps(asdict(job)))
        tmp.replace(self.folder / f"{job.id}.json")

    def _load(self, job_id: str) -> Job:
        data = json.loads((self.folder / f"{job_id}.json").read_text())
        data["steps"] = [Step(**{**s, "ok_codes": tuple(s["ok_codes"])}) for s in data["steps"]]
        return Job(**data)

    def run(self, job_id: str) -> None:
        job = self._load(job_id)
        job.status = "running"
        self._save(job)
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock, "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH)
            ok = True
            for step in job.steps:
                try:
                    res = subprocess.run(
                        step.argv,
                        cwd=step.cwd,
                        env={**os.environ, **step.env},
                        capture_output=True,
                        text=True,
                        timeout=STEP_TIMEOUT,
                        check=False,
                    )
                    job.log = (job.log + res.stdout + res.stderr)[-LOG_TAIL:]
                    ok = res.returncode in step.ok_codes
                except (OSError, subprocess.TimeoutExpired) as exc:
                    job.log = (job.log + f"\n{exc}")[-LOG_TAIL:]
                    ok = False
                self._save(job)
                if not ok:
                    break
        job.status = "done" if ok else "failed"
        job.finished = time.time()
        self._save(job)

    def _worker(self) -> None:
        while True:
            self.run(self.queue.get())
