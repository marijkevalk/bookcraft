# Where we left off (2026-12-01, after the big tuning weekend)

Read this first when picking the work back up.

## State

- Live release `6234245`; deploy routine healthy (`/var/log/bookcraft-deploy.log`).
- Web page online at https://kdp-formatter.marijkevalk.nl (one delivery: upload →
  analysis report + complete book; downloads carry the round's date/time).
- **Three profiles** (2026-12-01): `default_profile` (neutral base),
  `susanne_pe_profile` (Susanne's questionnaire answers — the PRD's "Kristiaan"
  attribution was wrong — plus all of Marijke's 2026-11-30 look decisions),
  `sk_romans_profile` (placeholder, PRD I12). The code is fully generic: every
  element value lives in the profile.
- **The element vocabulary** is the tool's contract: one PRD table — element →
  recognition → profile rule → neighbour rules (fixed / profile / convention) →
  checks. A book is a flat sequence of elements; adding one = four steps.
- pe-buch: latest full round gate OK; remaining check failures are
  manuscript-side only (13 low-dpi images, 1 missing caption, 2 heading-level
  skips). The rerun script `/tmp/claude-0/kdp-pebuch-rerun.sh` (run in TW0 —
  `!` commands can no longer sudo) switches pe-buch to `susanne_pe_profile`
  and runs analyze + format; release-agnostic since 2026-12-01.

## Open — tool side

1. **Element inventory in the report** (promised): a section with per-element
   counts (quotes, letters, lists, …) so the client reads the book through the
   same vocabulary. ~1 hour in report.py/analysis.py.
2. **Idempotence test** (PRD decision, asked 2026-11-30): formatting a formatted
   book must change nothing. Its own careful round.
3. Marijke's polish list (her status message): page-break polish (widows/orphans,
   tables split over two pages — cantSplit exists, verify), whether some lists
   should become one item per paragraph, whether bold lead-ins (blank line after
   some, not others — as in the manuscript) should be streamlined.
4. **I12**: fill `sk_romans_profile` and migrate `romans/` onto this engine
   (scene breaks etc. as elements, AI analysis as optional step; revisits I3).
   Days, not an evening. After I11 (second-book proof).

## Open — client side (Susanne)

- Q14: body text choice on the sample pages (now provisionally Marijke's A, 11/16).
- Q25 table titles, Q26 unnumbered caption, Q27 sharper files for 13 images.
- Marijke's own read-through of the latest e-book.

## Good to know

- `book-susanne` by hand: as `sudo -u kdpweb …` with HOME=/srv/bookcraft/web-home
  and BOOK_SUSANNE_LO_PROFILE=/srv/bookcraft/web-home/lo-profile (else LibreOffice
  fails); full recipe in the rerun script.
- KDP romans' AI analysis needs a Claude login for `kdpweb`; its card says
  "under construction".
- Deploy/smoke failures: `/var/log/bookcraft-deploy.log`,
  `/srv/bookcraft/state/book-susanne-errors.log`.
- Not built: check 10.2 (outside links reachable — optional).
- Rotate the Hostinger token at Hostinger when convenient (chat-leak 2026-11-30).
