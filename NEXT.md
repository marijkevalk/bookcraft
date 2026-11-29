# Where we left off (2026-11-29)

Paused for a server reboot. Read this first when picking the work back up.

## State

- Everything built for `book_susanne/` and `web/` is pushed and **live** (release `e0ad202`).
  The deploy smoke test runs the whole book_susanne flow on a made-up book — analyse,
  preview, approve, format, print PDFs — with real LibreOffice, and passes.
- After the reboot, check: `/srv/bookcraft/current/deploy/deploy.py --status`, and the deploy
  routine still running (log `/var/log/bookcraft-deploy.log`, every 5 minutes).

## Next steps (both need Marijke)

1. **Web page online** — `web/SETUP.md`, one step at a time: DNS record `kdp-formatter` →
   the service user `kdpweb` → the login (`kdp-web set-password`) → the systemd service →
   the Caddy block → try it. The app itself is already in the live release.
2. **The first real book** — its project is in `/srv/bookcraft/books/`. The analysis asks
   26 "heading or normal text?" questions; answer them (`book-susanne answer …`, or on the
   web page once it is online), then `book-susanne preview` = Delivery 1 for the client.

## Good to know

- Why a release failed its smoke test: `/var/log/bookcraft-deploy.log` and
  `/srv/bookcraft/state/book-susanne-errors.log`.
- Not built: 10.2 (are outside links reachable — optional, needs the internet).
- KDP romans' AI analysis on the web page needs a Claude login for the `kdpweb` user.
