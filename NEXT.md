# Where we left off (2026-11-30, end of day)

The web page is online, the workflow is one delivery, and pe-buch is formatted
to Marijke's taste (round-011, gate OK). Read this first when picking back up.

## State

- Live release `bfecd28`, deploy routine healthy (log `/var/log/bookcraft-deploy.log`).
- **Web page online**: all of `web/SETUP.md` done; https://kdp-formatter.marijkevalk.nl
  answers 200. Caddy backup `Caddyfile.bak-20261130-034245`; zone backup in
  `/root/opus/data/dns-backups/`.
- **One delivery** (PRD decision 2026-11-30): the two-delivery stop-and-wait from the
  client's AI brief is dropped. Upload = analyze → format; `format` needs no approval
  (body = stored choice or profile proposal). `preview`/`approve` remain optional;
  print PDFs still need the stored approval. Book workflow page stays hidden.
- **A long day of look & report tuning on the first real book** (all in PRD Decisions,
  2026-11-30): safe heading picks (uncertain bold line → text, listed for correction);
  front matter + italic blank lines (letters) keep the manuscript layout; indents kept;
  list items keep breaks in the e-book; list spacing streamlined; quote attribution
  binds to its quote; tables vertically centred, numbers right-aligned per column;
  TOC/lists without dot leaders, with page numbers also in the e-book, hanging indent
  in the lists; chapter start 0.12 page (also e-book); stray edge spaces removed (0.20);
  trailing heading colons removed + announced in a "Content changes" box (0.21);
  report restructured (overview → findings detail → checks) + Word-breaks list.
- **pe-buch round-011**: 136 pp, 320 passed, gate OK. Remaining failures are
  manuscript-side: 13 images < 300 dpi (print only), 1 image without caption (ch. 5),
  2 heading-level skips (e-book nav). TOC colon ("Quellenverzeichnis:") is now removed
  by 0.21.

## Next steps

1. Marijke checks the e-book + report of round-011; corrections via `book-susanne
   answer` or the hidden book page (`/susanne/pe-buch`).
2. Client-side: sharper images for print, caption for the chapter-5 image.

## Good to know

- Run `book-susanne` by hand as `sudo -u kdpweb …` with HOME=/srv/bookcraft/web-home
  and BOOK_SUSANNE_LO_PROFILE=/srv/bookcraft/web-home/lo-profile (else LibreOffice
  fails); recipe in `/tmp/claude-0/kdp-pebuch-rerun.sh` while it survives.
- KDP romans' AI analysis needs a Claude login for `kdpweb`; its card is marked
  "under construction" on the home page.
- Why a release failed its smoke test: `/var/log/bookcraft-deploy.log` and
  `/srv/bookcraft/state/book-susanne-errors.log`.
- Not built: 10.2 (outside links reachable — optional, needs the internet).
- The Hostinger token was echoed into a chat transcript on 2026-11-30 (paste mishap) —
  rotate it at Hostinger when convenient.
