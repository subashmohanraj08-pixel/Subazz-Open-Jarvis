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
    return path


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
        path = home_dir() / "config.json"
        path.write_text(json.dumps(dict(self), indent=2, ensure_ascii=False), encoding="utf-8")


def get_token() -> str:
    """Secret that the web UI must send. Created once, kept in ~/.jarvis/token."""
    path = home_dir() / "token"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 16:
            return token
    token = secrets.token_urlsafe(24)
    path.write_text(token, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token
