"""Sign-in: a PIN or password kept as a salted hash, short-lived sessions, and a lockout after wrong tries."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

from .config import write_private

MIN_LEN, MAX_LEN = 4, 64
ITERATIONS = 200_000
MAX_TRIES = 5
LOCKOUT_SECONDS = 60          # first lockout; it doubles each time, up to an hour
MAX_LOCKOUT = 3600
SESSION_SECONDS = 8 * 3600


class AuthError(Exception):
    pass


class Auth:
    """One owner, one PIN. Pass `clock` in tests to control time."""

    def __init__(self, home: Path, clock=time.time):
        self.path = Path(home) / "auth.json"
        self._clock = clock
        self._lock = threading.Lock()
        self._fails = 0
        self._locked_until = 0.0
        self._strikes = 0
        self._sessions: Dict[str, float] = {}

    # ----- the stored PIN
    def _read(self) -> Optional[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and {"salt", "hash", "iterations"} <= set(data):
                return data
        except (OSError, ValueError):
            pass
        return None

    def is_set(self) -> bool:
        return self._read() is not None

    @staticmethod
    def _digest(pin: str, salt: bytes, iterations: int) -> bytes:
        return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, iterations)

    def set_pin(self, pin: str, current: Optional[str] = None) -> str:
        """Create or change the PIN. Changing it needs the current one. Returns a fresh session."""
        pin = str(pin)
        if not MIN_LEN <= len(pin) <= MAX_LEN:
            raise AuthError(f"Use {MIN_LEN} to {MAX_LEN} characters.")
        if self.is_set():
            ok, msg = self.check(current or "")
            if not ok:
                raise AuthError(msg)
        salt = secrets.token_bytes(16)
        record = {
            "iterations": ITERATIONS,
            "salt": base64.b64encode(salt).decode(),
            "hash": base64.b64encode(self._digest(pin, salt, ITERATIONS)).decode(),
        }
        with self._lock:
            write_private(self.path, json.dumps(record))
            self._sessions.clear()  # old sessions end when the PIN changes
        return self._new_session()

    def remove_pin(self) -> None:
        with self._lock:
            try:
                self.path.unlink()
            except OSError:
                pass
            self._sessions.clear()

    # ----- checking a PIN, with lockout
    def check(self, pin: str) -> Tuple[bool, str]:
        record = self._read()
        if record is None:
            return True, ""
        now = self._clock()
        with self._lock:
            if now < self._locked_until:
                wait = int(self._locked_until - now) + 1
                return False, f"Too many wrong tries. Wait {wait} seconds."
        salt = base64.b64decode(record["salt"])
        good = hmac.compare_digest(self._digest(str(pin), salt, int(record["iterations"])),
                                   base64.b64decode(record["hash"]))
        with self._lock:
            if good:
                self._fails = self._strikes = 0
                return True, ""
            self._fails += 1
            if self._fails >= MAX_TRIES:
                self._fails = 0
                wait = min(MAX_LOCKOUT, LOCKOUT_SECONDS * 2 ** self._strikes)
                self._strikes += 1
                self._locked_until = now + wait
                return False, f"Too many wrong tries. Wait {wait} seconds."
            return False, f"Wrong PIN. {MAX_TRIES - self._fails} tries left."

    def locked_out(self) -> bool:
        return self._clock() < self._locked_until

    # ----- sessions
    def _new_session(self) -> str:
        sid = secrets.token_urlsafe(24)
        with self._lock:
            now = self._clock()
            self._sessions = {k: v for k, v in self._sessions.items() if v > now}
            self._sessions[sid] = now + SESSION_SECONDS
        return sid

    def login(self, pin: str) -> Tuple[Optional[str], str]:
        ok, msg = self.check(pin)
        return (self._new_session(), "") if ok else (None, msg)

    def session_ok(self, sid: str) -> bool:
        """No PIN set means no sign-in is needed."""
        if not self.is_set():
            return True
        with self._lock:
            expiry = self._sessions.get(str(sid or ""))
            return bool(expiry and expiry > self._clock())

    def logout(self, sid: str) -> None:
        with self._lock:
            self._sessions.pop(str(sid or ""), None)
