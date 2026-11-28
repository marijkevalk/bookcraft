"""kdp-web set-password | serve"""

from __future__ import annotations

import argparse
import getpass
import sys

from kdp_web import __version__
from kdp_web.auth import set_password
from kdp_web.config import Config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kdp-web")
    parser.add_argument("--version", action="version", version=f"kdp-web {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("set-password", help="set the page's own login (stored hashed)")
    serve = sub.add_parser("serve", help="run the page behind the web server")
    serve.add_argument("--port", type=int, default=8095)
    args = parser.parse_args(argv)
    cfg = Config.from_env()
    if args.cmd == "set-password":
        first = getpass.getpass("Type the new login phrase (at least 10 characters) ")
        if first != getpass.getpass("Once more "):
            print("The two differ.", file=sys.stderr)
            return 1
        try:
            set_password(cfg.state, first)
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"Saved, hashed, in {cfg.state}.")
        return 0
    import uvicorn

    from kdp_web.app import create_app

    uvicorn.run(create_app(cfg), host="127.0.0.1", port=args.port, proxy_headers=False)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
