"""The page's own password (PRD O5): stored hashed (scrypt), signed session
cookies, limited login attempts, a CSRF token on every form."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import defaultdict
from pathlib import Path

SESSION_HOURS = 12
MAX_FAILURES = 5
WINDOW_SEC = 15 * 60
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.strip().split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32
        )
        return hmac.compare_digest(got.hex(), digest)
    except (ValueError, TypeError):
        return False


def _private_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    path.chmod(0o600)


def set_password(state: Path, password: str) -> None:
    if len(password) < 10:
        raise ValueError("use at least 10 characters")
    _private_file(state / "password", hash_password(password) + "\n")


class Auth:
    def __init__(self, state: Path) -> None:
        self.state = state
        secret = state / "secret"
        if not secret.exists():
            _private_file(secret, secrets.token_hex(32) + "\n")
        self.secret = secret.read_text().strip().encode()
        self.failures: dict[str, list[float]] = defaultdict(list)

    # --- password -------------------------------------------------------------
    def configured(self) -> bool:
        return (self.state / "password").exists()

    def blocked(self, ip: str) -> bool:
        now = time.time()
        self.failures[ip] = [t for t in self.failures[ip] if now - t < WINDOW_SEC]
        return len(self.failures[ip]) >= MAX_FAILURES

    def login(self, ip: str, password: str) -> str | None:
        """A session token, or None (wrong password or too many attempts)."""
        if self.blocked(ip) or not self.configured():
            return None
        if verify_password(password, (self.state / "password").read_text()):
            self.failures.pop(ip, None)
            return self.session()
        self.failures[ip].append(time.time())
        return None

    # --- sessions and forms ---------------------------------------------------
    def _sign(self, text: str) -> str:
        return hmac.new(self.secret, text.encode(), hashlib.sha256).hexdigest()

    def session(self) -> str:
        expires = str(int(time.time()) + SESSION_HOURS * 3600)
        nonce = secrets.token_hex(8)
        return f"{expires}.{nonce}.{self._sign(expires + '.' + nonce)}"

    def valid(self, token: str | None) -> bool:
        if not token or token.count(".") != 2:
            return False
        expires, nonce, sig = token.split(".")
        if not hmac.compare_digest(sig, self._sign(expires + "." + nonce)):
            return False
        return expires.isdigit() and int(expires) > time.time()

    def csrf(self, token: str) -> str:
        return self._sign("csrf|" + token)[:32]

    def csrf_ok(self, token: str | None, value: str | None) -> bool:
        return bool(token and value and hmac.compare_digest(self.csrf(token), value))
