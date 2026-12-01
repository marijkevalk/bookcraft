# Where we left off (2026-12-01, evening)

Read this first when picking the work back up.

## State

- Live release `88945f6`; deploy routine healthy (`/var/log/bookcraft-deploy.log`).
- **The web flow is a wizard** (kdp-formatter.marijkevalk.nl, root goes straight
  there): screen 1 only the upload (name/profile/corrections-source prefilled
  from the last run, suggested name always free); job pages say "Analyzing /
  Formatting the manuscript" and click through automatically; screen 2 is one
  table — per element type the count and "x | x | x" (sure/almost/unsure) with
  a View button opening the full inventory filtered to that type, unsure lines
  carry their dropdown inline, plus the numbered-headings switch and the
  unnumbered→text bulk button; Format bottom-right; screen 3 is two buttons
  (Download e-book / Download report) plus a checks summary. Books overview on
  /susanne/books. Deploy ticks every minute now (RT-043).
- **Element inventory** (`Element_Inventory.html/pdf`) is written by every
  analysis, before formatting: counts per element with recognition + settings,
  then the whole book as a flat element sequence with certainty colours
  (green rule / blue answered / amber tool's pick / purple convention).
- **Three profiles**: `default_profile`, `susanne_pe_profile` (the questionnaire
  answers — Susanne's — plus all look decisions), `sk_romans_profile`
  (placeholder, I12). Code is fully generic; book settings.yml = the book's
  memory (profile, corrections, body choice, versions); every round snapshots
  `layout.yml`.
- **Idempotence guaranteed + tested**: formatting a formatted book changes
  nothing (print and e-book).
- **The element vocabulary** table in the PRD is the contract (recognition →
  profile rule → neighbour rules fixed/profile/convention → checks 15.9/15.10/15.11).
- pe-buch: last full round gate OK; only manuscript-side failures remain
  (13 low-dpi images, 1 missing caption, 2 heading-level skips).

## Next steps

1. Marijke walks the new three-step flow in the browser (pe-buch → "Review /
   new version" → re-upload the manuscript as a new version → check → make).
2. Her read-through of the fresh e-book; leftover oddities are picks to flip.
3. Client (Susanne): body-text choice on the sample pages (Q14; now Marijke's A),
   table titles (Q25), the unnumbered caption (Q26), sharper images (Q27).
   Answered 2026-12-02: no cut paragraphs (widow control, already on), tables on
   one page when they fit (built), uniform table-row spacing (built), bold
   lead-ins streamlined (blank removal does this) — nothing new to build.
4. Print flow parked (2026-12-02): format is e-book only, so `print-pdf` can
   no longer source Paperback/Hardcover DOCX from the format round — when the
   print editions return, print-pdf must build them itself (or format grows a
   --print flag). The deploy smoke skips the print steps until then.
5. Later, noted in the PRD: per-element previews with live adjustment;
   interactive analysis when whole blocks are doubtful; I12 (romans as
   `sk_romans_profile` on this engine) after the second-book proof (I11).

## Good to know

- `book-susanne` by hand: `sudo -u kdpweb …` with HOME=/srv/bookcraft/web-home and
  BOOK_SUSANNE_LO_PROFILE=/srv/bookcraft/web-home/lo-profile; recipe in
  `/tmp/claude-0/kdp-pebuch-rerun.sh` while it survives (web flow replaces it).
- New CLI since 2026-12-01: `profile NAME`, `adopt SOURCE`, plus `add-version`.
- KDP romans' AI analysis needs a Claude login for `kdpweb` ("under construction").
- Failures: `/var/log/bookcraft-deploy.log`, `/srv/bookcraft/state/book-susanne-errors.log`.
- Not built: check 10.2 (outside links reachable — optional).
- Rotate the Hostinger token at Hostinger when convenient (chat-leak 2026-11-30).
