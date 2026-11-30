# Where we left off (2026-11-30)

The web page went online today. Read this first when picking the work back up.

## State

- Live release `54ded7f`, deploy routine healthy (log `/var/log/bookcraft-deploy.log`).
- **Web page online** (2026-11-30): all of `web/SETUP.md` done — DNS A `kdp-formatter`,
  the `kdpweb` user, the login phrase, the `kdp-web` systemd service (port 8095, active),
  the Caddy block (backup `Caddyfile.bak-20261130-034245`). https://kdp-formatter.marijkevalk.nl
  answers 200. Zone backup in `/root/opus/data/dns-backups/`.

## Next steps

1. **KDP susanne redesign live?** — pushed 2026-11-30 (auto-decide + new list page,
   modern look): check the deploy picked it up, then try the page. Uncertain headings
   no longer block: the tool picks the best kind itself and lists the picks at the top
   of the analysis report (PRD F4 changed; corrections on the book page).
2. **The first real book (pe-buch)** — open it on the page and run the analysis +
   Delivery 1; the 26 questions are now tool picks to check in the report, not a gate.

## Good to know

- Run `book-susanne` by hand as `sudo -u kdpweb …` from now on (the files are kdpweb's).
- KDP romans' AI analysis on the web page needs a Claude login for the `kdpweb` user;
  without it that one button fails (the formatting doesn't).
- Why a release failed its smoke test: `/var/log/bookcraft-deploy.log` and
  `/srv/bookcraft/state/book-susanne-errors.log`.
- Not built: 10.2 (are outside links reachable — optional, needs the internet).
- The Hostinger token was echoed into a chat transcript on 2026-11-30 (paste mishap) —
  rotate it at Hostinger when convenient.
