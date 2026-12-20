"""Configuration and on-disk locations (~/.jarvis by default)."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict

DEFAULTS: Dict[str, Any] = {
    "name": "Boss",                      # what Jarvis calls you
    "brain": "auto",                     # auto | ollama | openai | offline
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2",
    "openai_url": "http://127.0.0.1:1234/v1",   # LM Studio, llama.cpp server, vLLM...
    "openai_model": "local-model",
    "openai_key": "",
    "port": 8765,                        # web UI port (always bound to 127.0.0.1)
    "max_steps": 5,                      # tool calls allowed per request
    "confirm_level": "risky",            # risky = ask only for risky actions, all = ask for everything
    "file_roots": [],                    # folders Jarvis may touch; empty = your home folder
    "voice_lang": "en-IN",
}


def home_dir() -> Path:
    base = os.environ.get("JARVIS_HOME")
    path = Path(base).expanduser() if base else Path.home() / ".jarvis"
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)  # settings, token and personal data: owner only
    except OSError:
        pass
    return path


def write_private(path: Path, text: str) -> None:
    """Write a file that only its owner can read (mode 600), replacing the old one in a single step."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


class Config(dict):
    def __init__(self, data: Dict[str, Any] = None):
        super().__init__(DEFAULTS)
        if data:
            self.update({k: v for k, v in data.items() if k in DEFAULTS})

    @classmethod
    def load(cls) -> "Config":
        path = home_dir() / "config.json"
        data: Dict[str, Any] = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        cfg = cls(data)
        if not path.exists():
            cfg.save()
        return cfg

    def save(self) -> None:
        # config.json may hold an API key, so it is written owner-only
        write_private(home_dir() / "config.json", json.dumps(dict(self), indent=2, ensure_ascii=False))


def get_token() -> str:
    """Secret that the web UI must send. Created once, kept in ~/.jarvis/token."""
    path = home_dir() / "token"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 16:
            return token
    token = secrets.token_urlsafe(24)
    write_private(path, token)
    return token
