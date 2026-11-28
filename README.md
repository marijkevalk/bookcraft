# bookcraft

Book production toolkit — one repo, two independent apps:

| Folder | What it does |
|---|---|
| [`romans/`](romans/README.md) | Formats romance manuscripts into the styled ebook + paperback template, and analyses manuscript quality (`book-formatter` / `bookcraft` CLI, local web UI) |
| [`book_susanne/`](book_susanne/README.md) | Lays out a non-fiction manuscript as paperback, hardcover and Kindle e-book DOCX |

Each folder is its own uv project — `cd` into it before running `uv run …`.
