# Where we left off (2026-11-30)

The web page is online and pe-buch is fully formatted. Read this first when picking
the work back up.

## State

- Live release `9732460`, deploy routine healthy (log `/var/log/bookcraft-deploy.log`).
- **Web page online** (2026-11-30): all of `web/SETUP.md` done — DNS A `kdp-formatter`,
  the `kdpweb` user, the login phrase, the `kdp-web` systemd service (port 8095, active),
  the Caddy block (backup `Caddyfile.bak-20261130-034245`). https://kdp-formatter.marijkevalk.nl
  answers 200. Zone backup in `/root/opus/data/dns-backups/`.
- **KDP susanne redesign live**: modern look; upload → analysis report + formatted book;
  uncertain headings decided by the tool, picks at the top of the report (PRD F4).
- **Book workflow page hidden for now** (Marijke, 2026-11-30): the overview card is all
  there is; `/susanne/<name>` still works by URL (approve/Delivery-2/print-pdf live there)
  but nothing links to it.
- **pe-buch formatted through Delivery 2** (round-007, gate OK): `Ebook_Formatted.docx`
  (the one Marijke wants for now) + paperback (135 pp) + hardcover. The four `4.2.x`
  headings were answered as subchapter to match the book's own TOC (22 tool picks remain).
  Delivery 1 (round-006) recorded as approved by Marijke, body A (11 pt / 16 pt).

## Known manuscript issues (client-side, non-blocking)

- 13 images below 300 dpi at print size (print files only; e-book unaffected) — swap
  sharper files via `book-susanne swap-image` / the hidden book page.
- 1 image without a caption (chapter 5).
- E-book navigation: chapters 3 and 5 jump chapter → subheading (level skip), as in
  the manuscript.

## Next steps

1. Show the e-book to Susanne/the client; corrections to heading picks via
   `book-susanne answer` (or unhide the book page).
2. Print PDFs (Delivery 3) when the print files matter: needs Delivery 2 approval first.

## Good to know

- Run `book-susanne` by hand as `sudo -u kdpweb …` with HOME=/srv/bookcraft/web-home,
  BOOK_SUSANNE_LO_PROFILE=/srv/bookcraft/web-home/lo-profile (else LibreOffice fails);
  full recipe in `/tmp/claude-0/kdp-pebuch-full.sh` while it survives.
- KDP romans' AI analysis on the web page needs a Claude login for the `kdpweb` user;
  without it that one button fails (the formatting doesn't).
- Why a release failed its smoke test: `/var/log/bookcraft-deploy.log` and
  `/srv/bookcraft/state/book-susanne-errors.log`.
- Not built: 10.2 (are outside links reachable — optional, needs the internet).
- The Hostinger token was echoed into a chat transcript on 2026-11-30 (paste mishap) —
  rotate it at Hostinger when convenient.
