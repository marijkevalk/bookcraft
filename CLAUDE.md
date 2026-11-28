# bookcraft

> Book production toolkit — one repo, independent apps.

## Layout

- `romans/` — romance formatter + manuscript analysis. Own `CLAUDE.md`, own uv project.
- `book_susanne/` — non-fiction book layout (paperback, hardcover, Kindle e-book DOCX).
  Client specs: `book_susanne/docs/client-specs.md`; requirements: `book_susanne/PRD.md`.
- `deploy/` — server operations, stdlib only: the automatic deploy (`deploy.py`) and the nightly book backup (`backup.py`).
- `web/` — the web page (PRD F12, `kdp-formatter.marijkevalk.nl`): front end only, runs each
  app's own command. Own login (hashed), runs as user `kdpweb` (systemd `kdp-web`, behind
  Caddy). One-time server setup: `web/SETUP.md`.

Run every `uv` command from inside the app's folder.

## Deploy (PRD T3)

- Live code runs from `/srv/bookcraft/current` (a release folder), **never from this work folder**.
- `deploy/deploy.py` runs every 5 minutes (Opus routine): newest `master` commit with green CI →
  build `releases/<sha>` → smoke test (real format-book run) → switch `current` → check →
  switch back on failure. Failures land as a note in Marijke's Opus inbox.
- `/srv/book-formatter/format-book.sh` (Kristiaan's SSH command) uses `/srv/bookcraft/current/romans`
  and holds a shared lock on `/srv/bookcraft/state/jobs.lock`, so a deploy waits for running jobs.
- So: a change goes live only by pushing to `master` with green CI. `deploy.py --status` / `--rollback`.
- Why a release failed its smoke test: `/var/log/bookcraft-deploy.log` (the error) and
  `/srv/bookcraft/state/book-susanne-errors.log` (every failed book-susanne step or content gate).

## Server needs (book_susanne)

- LibreOffice (`soffice`), the Source Sans Pro fonts and the hyphenation patterns `hyphen-de`,
  `hyphen-en-us` (apt) — without them the print PDFs have no hyphenation.
- LibreOffice snaps some page sizes to a nearby paper format on import (6 × 9 in comes out
  0.16 pt taller); `render.to_pdf` nudges a copy until the PDF is exact and remembers the
  nudge in `/srv/bookcraft/state/page-nudges.json`.

## Rules

- This repo is public: never commit manuscripts or client deliverables (`book_susanne/manuscript/` is gitignored).

## Book backup (PRD O7)

- `deploy/backup.py` (Opus routine, nightly): `/srv/bookcraft/books` → encrypted rclone remote
  `BOOKCRAFT_BOOKS_BACKUP_REMOTE` (OneDrive `Backups/bookcraft-books`), one dated snapshot per night,
  pruned 7 daily / 4 weekly / 12 monthly. `--restore-test` (weekly) pulls the newest back and checks
  every original's checksum. Key in `/root/opus/.env` (kept safe by Opus's secrets backup).
