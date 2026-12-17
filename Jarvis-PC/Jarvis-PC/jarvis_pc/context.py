"""Shared state handed to every tool."""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

from .config import Config, home_dir
from .safety import Audit


class Context:
    def __init__(self, cfg: Optional[Config] = None):
        self.cfg = cfg if cfg is not None else Config.load()
        self.home = home_dir()
        self.audit = Audit(self.home / "audit.jsonl")
        self._events: List[Dict[str, str]] = []
        self._lock = threading.Lock()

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
