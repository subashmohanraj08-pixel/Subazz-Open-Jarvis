"""Shared state handed to every tool."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

import ipaddress
import urllib.parse

from .config import Config, home_dir
from .safety import Audit


def _is_local_url(url: str) -> bool:
    host = (urllib.parse.urlparse(str(url)).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Context:
    def __init__(self, cfg: Optional[Config] = None):
        self.cfg = cfg if cfg is not None else Config.load()
        self.home = home_dir()
        self.audit = Audit(self.home / "audit.jsonl")
        self._events: List[Dict[str, str]] = []
        self._lock = threading.Lock()
        self.spoken_reply = False  # the web screen is about to read the answer aloud: answer in short Tanglish
        self.voice_mode = False   # True in the background voice assistant: private data is never read aloud

    def private_data_ok(self) -> bool:
        """True only when every model Jarvis might talk to runs on this computer.

        Contacts and WhatsApp messages are shown to the model, so they are withheld
        whenever a remote server could be the brain.
        """
        if self.voice_mode:
            return False          # spoken aloud: contacts and chats stay off the prompt
        mode = self.cfg.get("brain", "auto")
        if mode == "offline":
            return True
        urls = []
        if mode in ("auto", "ollama"):
            urls.append(self.cfg.get("ollama_url", ""))
        if mode in ("auto", "openai"):
            urls.append(self.cfg.get("openai_url", ""))
        return all(_is_local_url(u) for u in urls)

    def roots(self) -> List[Path]:
        raw = self.cfg.get("file_roots") or []
        roots = [Path(os.path.expanduser(str(r))).resolve() for r in raw]
        return roots or [Path.home().resolve()]

    # Alerts raised in the background (timers). The web UI drains them.
    def push_event(self, kind: str, text: str) -> None:
        with self._lock:
            self._events.append({"kind": kind, "text": text})
            del self._events[:-50]

    def drain_events(self) -> List[Dict[str, str]]:
        with self._lock:
            out, self._events = self._events, []
        return out
