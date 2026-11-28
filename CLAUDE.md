# bookcraft

> Book production toolkit — one repo, two independent apps.

## Layout

- `romans/` — romance formatter + manuscript analysis. Own `CLAUDE.md`, own uv project.
  Live dependency: `/srv/book-formatter/format-book.sh` hardcodes `PROJECT_DIR=/root/apps/bookcraft/romans` — update it if this folder moves.
- `book_susanne/` — non-fiction book layout (paperback, hardcover, Kindle e-book DOCX).
  Client specs: `book_susanne/docs/client-specs.md`; requirements: `book_susanne/PRD.md`.

Run every `uv` command from inside the app's folder.

## Rules

- This repo is public: never commit manuscripts or client deliverables (`book_susanne/manuscript/` is gitignored).
