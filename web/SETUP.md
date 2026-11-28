# Putting the web page online (once)

The page itself deploys like everything else (push to `master`, green CI, the
5-minute deploy). These steps set up what lives outside the repo. Run them as
root on the server, in this order.

1. **DNS** — an A record `kdp-formatter` → the server's IPv4, at Hostinger (the
   same API call as the other subdomains; additive, `overwrite: false`).
2. **Its own user and folders** — the page never runs as root:
   ```
   useradd --system --home-dir /srv/bookcraft/web-home --create-home --shell /usr/sbin/nologin kdpweb
   groupadd -f bookcraft && usermod -aG bookcraft kdpweb
   chgrp bookcraft /srv/bookcraft/state/jobs.lock && chmod 664 /srv/bookcraft/state/jobs.lock
   install -d -o kdpweb -g kdpweb -m 700 /srv/bookcraft/state/web /srv/bookcraft/romans-runs
   chown -R kdpweb:kdpweb /srv/bookcraft/books
   ```
   From now on run `book-susanne` by hand as that user too
   (`sudo -u kdpweb …`), so the page can keep writing to the books.
3. **The login** (stored hashed):
   ```
   sudo -u kdpweb env KDP_WEB_STATE=/srv/bookcraft/state/web /srv/bookcraft/current/web/.venv/bin/kdp-web set-password
   ```
4. **The service**:
   ```
   cp /srv/bookcraft/current/web/deploy/kdp-web.service /etc/systemd/system/
   systemctl daemon-reload && systemctl enable --now kdp-web
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8095/login   # 200
   ```
5. **HTTPS** — add `deploy/Caddyfile.snippet` to `/etc/caddy/Caddyfile`, then
   `caddy validate --config /etc/caddy/Caddyfile && systemctl reload caddy`.
6. **Try it** — https://kdp-formatter.marijkevalk.nl: log in, both options.

Notes
- Chromium for the report PDFs is installed by the deploy in `/opt/ms-playwright`.
- KDP romans' AI quality analysis calls Claude: it needs a Claude login for the
  `kdpweb` user; without it that one button fails (the formatting doesn't).
- Uploads: `.docx` only, no macros, 60 MB at most; images PNG/JPEG/TIFF.
