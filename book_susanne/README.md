# bookcraft — book_susanne

Lays out a non-fiction manuscript (`.docx`) as three editable Word files —
paperback, hardcover and a Kindle e-book DOCX — with rules, no AI. The content
stays exactly as it is; only the formatting changes.

- **Client specs** (the client's own specs and to-do list): [docs/client-specs.md](docs/client-specs.md)
- **Requirements**: [PRD.md](PRD.md) — with the full check list as Appendix A
- **Input**: `manuscript/original/` — the client's DOCX, read-only, never committed

## Status

Step 1 (analysis + PDF report) is built. Next: the checker (step 2), then the
structure preview and sample pages (step 3). See *Delivery order* in the PRD.

## Use (on the server, until the web page exists)

```bash
cd book_susanne
uv run book-susanne init MANUSCRIPT.docx --name BOOK      # → /srv/bookcraft/books/BOOK
uv run book-susanne analyze --name BOOK                    # → rounds/round-NNN/report.pdf
uv run book-susanne answer --name BOOK "LINE" subheading   # answer a question from the report
uv run book-susanne add-version NEWER.docx --name BOOK     # a newer manuscript version
```

Book projects live outside the repo and outside the release folder
(`/srv/bookcraft/books`, PRD O1). Every run makes a new round; nothing is
overwritten, and the original stays byte-identical.

## Development

```bash
uv run pytest            # tests on a made-up manuscript (never a client's)
uv run ruff check .
uv run mypy src/
```
