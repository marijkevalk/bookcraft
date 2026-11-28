"""Where things are on the server; every path can be set by environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    state: Path  # password hash, session secret, jobs
    current: Path  # the live bookcraft release (romans/, book_susanne/)
    books: Path  # book_susanne's book projects
    romans_runs: Path  # KDP romans: one folder per run
    romans_template: Path
    jobs_lock: Path  # shared with the deploy: it waits while a job runs
    secure_cookies: bool = True
    max_upload_mb: int = 60

    @classmethod
    def from_env(cls) -> Config:
        e = os.environ.get
        root = Path(e("BOOKCRAFT_ROOT", "/srv/bookcraft"))
        return cls(
            state=Path(e("KDP_WEB_STATE", str(root / "state" / "web"))),
            current=Path(e("KDP_WEB_RELEASE", str(root / "current"))),
            books=Path(e("BOOK_SUSANNE_BOOKS", str(root / "books"))),
            romans_runs=Path(e("KDP_WEB_ROMANS", str(root / "romans-runs"))),
            romans_template=Path(e("KDP_WEB_TEMPLATE", "/srv/book-formatter/template.docx")),
            jobs_lock=Path(e("KDP_WEB_LOCK", str(root / "state" / "jobs.lock"))),
            secure_cookies=e("KDP_WEB_INSECURE_COOKIES", "") != "1",
            max_upload_mb=int(e("KDP_WEB_MAX_MB", "60")),
        )
