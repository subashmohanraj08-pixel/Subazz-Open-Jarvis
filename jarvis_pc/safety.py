"""The safety layer: command blocklist, file sandbox, audit log.

Jarvis can only touch what this module allows. The real protection is the
approval step in agent.py; the blocklist below is a seatbelt, not a wall.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import List, Tuple

SAFE, CONFIRM, BLOCKED = "safe", "confirm", "blocked"

_DRIVE_ROOT = r"(?:\s|^)[a-z]:\\?(?:\*(?:\.\*)?)?\s*$"

_BLOCKED = [
    (re.compile(p, re.I), why)
    for p, why in [
        (r"\brm\s+(?:-\w+\s+)*-\w*[rf]\w*\s+(?:--no-preserve-root\s+)?(?:/\*?|~/?\*?|\$home/?\*?|\*)(?:\s|$)",
         "recursive delete of / or your home folder"),
        (r"--no-preserve-root", "bypasses root protection"),
        (r"\bmkfs(?:\.\w+)?\b", "formats a disk"),
        (r"\bdd\s+[^\n]*of=/dev/", "writes straight to a disk device"),
        (r">\s*/dev/(?:sd|nvme|disk)", "writes straight to a disk device"),
        (r"\bformat\s+[a-z]:", "formats a drive"),
        (r"\bdiskpart\b", "disk partitioning"),
        (r"\bbcdedit\b", "boot configuration"),
        (r"\breg\s+delete\b", "deletes registry keys"),
        (r"\bcipher\s+/w", "wipes free disk space"),
        (r"\bset-mppreference\b", "changes antivirus settings"),
        (r":\(\)\s*\{", "fork bomb"),
        (r"\bchmod\s+-R\s+0?777\s+/(?:\s|$)", "removes permissions on /"),
        (r"\b(?:curl|wget|iwr|invoke-webrequest)\b[^\n|]*\|\s*(?:sh|bash|zsh|iex|invoke-expression|powershell|pwsh)\b",
         "downloads and runs code in one step"),
        (r"\bpowershell(?:\.exe)?\b[^\n]*\s-e(?:nc(?:odedcommand)?)?\s", "encoded PowerShell command"),
        (r"\b(?:rd|rmdir|del|erase|remove-item)\b[^\n]*" + _DRIVE_ROOT, "deletes a whole drive"),
        (r"\b(?:rd|rmdir|del|erase|remove-item)\b[^\n]*\s[a-z]:\\(?:windows|users|program files)\\?\*?\s*$",
         "deletes a system folder"),
    ]
]

_SENSITIVE_DIRS = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", "user data", "keychains"}
_SENSITIVE_FILES = {
    "id_rsa", "id_ed25519", "id_ecdsa", ".netrc", "credentials", "login data", "cookies",
    "web data", "logins.json", "key4.db", "ntuser.dat",
}
_ALIASES = {"desktop", "downloads", "documents", "pictures", "music", "videos"}


def check_command(cmd: str) -> Tuple[str, str]:
    """Classify a shell command: blocked outright, or needs the user's approval."""
    text = (cmd or "").strip()
    if not text:
        return BLOCKED, "empty command"
    if len(text) > 2000:
        return BLOCKED, "command is too long"
    for rx, why in _BLOCKED:
        if rx.search(text):
            return BLOCKED, why
    return CONFIRM, "Run a shell command"


def is_sensitive(path: Path, jarvis_home: Path) -> bool:
    parts = [p.lower() for p in path.parts]
    if any(p in _SENSITIVE_DIRS for p in parts):
        return True
    if path.name.lower() in _SENSITIVE_FILES:
        return True
    try:
        path.relative_to(jarvis_home.resolve())
        return True  # Jarvis's own config, token and audit log
    except ValueError:
        return False


def resolve_path(raw: str, roots: List[Path], jarvis_home: Path) -> Path:
    """Turn user/LLM text into a real path, or raise PermissionError."""
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        raise PermissionError("no path given")
    first, sep, rest = text.replace("\\", "/").partition("/")
    if first.lower() in _ALIASES:
        text = str(Path.home() / first.capitalize() / rest) if rest else str(Path.home() / first.capitalize())
    path = Path(os.path.expandvars(os.path.expanduser(text)))
    if not path.is_absolute():
        path = roots[0] / path
    path = path.resolve()
    if not any(_inside(path, r) for r in roots):
        shown = ", ".join(str(r) for r in roots)
        raise PermissionError(f"{path} is outside the folders Jarvis may use ({shown})")
    if is_sensitive(path, jarvis_home):
        raise PermissionError(f"{path} is a protected location")
    return path


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _clip(value, limit: int = 300):
    if not isinstance(value, str):
        try:
            value = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            value = str(value)
    return value if len(value) <= limit else value[:limit] + f"... (+{len(value) - limit} chars)"


class Audit:
    """Append-only JSON-lines log of everything Jarvis was asked and did."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    def log(self, kind: str, **fields) -> None:
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind}
        rec.update({k: _clip(v) for k, v in fields.items()})
        line = json.dumps(rec, ensure_ascii=False)
        with self._lock:
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)   # owner-only log
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def tail(self, n: int = 20) -> List[dict]:
        if not self.path.exists():
            return []
        with self._lock:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-n:]
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out
