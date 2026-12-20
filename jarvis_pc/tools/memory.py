"""Long-term memory: facts about you and quick notes, stored as JSON in ~/.jarvis."""
from __future__ import annotations

import json
import threading
import time

from ..config import write_private
from . import tool

_lock = threading.Lock()


def _load(ctx, name, default):
    path = ctx.home / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(ctx, name, data):
    write_private(ctx.home / name, json.dumps(data, indent=2, ensure_ascii=False))


def facts(ctx, limit: int = 20) -> str:
    """Remembered facts as text, for the AI's prompt."""
    data = _load(ctx, "memory.json", {})
    return "\n".join(f"- {k}: {str(v)[:200]}" for k, v in list(data.items())[:limit]) or "(nothing yet)"


@tool("remember", "Remember a fact about the user for later, e.g. key='favourite editor', value='VS Code'.",
      {"key": "what it is", "value": "the fact"})
def remember(ctx, key, value):
    key, value = str(key).strip().lower()[:80], str(value).strip()[:500]
    if not key or not value:
        return "ERROR: need both a key and a value."
    with _lock:
        data = _load(ctx, "memory.json", {})
        data[key] = value
        _save(ctx, "memory.json", data)
    return f"Got it. I'll remember that {key} is {value}."


@tool("recall", "Look up something remembered earlier. Leave key empty to list everything.",
      {"key": "what to look up (optional)"}, readonly=True)
def recall(ctx, key=""):
    data = _load(ctx, "memory.json", {})
    key = str(key).strip().lower()
    if not key:
        return "\n".join(f"{k}: {v}" for k, v in data.items()) or "I don't have anything saved yet."
    if key in data:
        return f"{key}: {data[key]}"
    close = {k: v for k, v in data.items() if key in k or k in key}
    if close:
        return "\n".join(f"{k}: {v}" for k, v in close.items())
    return f"I don't have anything saved about '{key}'."


@tool("forget", "Forget something remembered earlier.", {"key": "what to forget"})
def forget(ctx, key):
    key = str(key).strip().lower()
    with _lock:
        data = _load(ctx, "memory.json", {})
        if key not in data:
            return f"I don't have '{key}' saved."
        del data[key]
        _save(ctx, "memory.json", data)
    return f"Forgot {key}."


@tool("add_note", "Save a quick note.", {"text": "the note"})
def add_note(ctx, text):
    with _lock:
        notes = _load(ctx, "notes.json", [])
        notes.append({"time": time.strftime("%Y-%m-%d %H:%M"), "text": str(text).strip()[:1000]})
        _save(ctx, "notes.json", notes)
    return "Note saved."


@tool("list_notes", "Show the most recent notes.", {"limit": "how many, default 10"}, readonly=True)
def list_notes(ctx, limit=10):
    notes = _load(ctx, "notes.json", [])
    try:
        n = max(1, min(int(limit), 50))
    except (TypeError, ValueError):
        n = 10
    if not notes:
        return "No notes yet."
    return "\n".join(f"{x['time']}  {x['text']}" for x in notes[-n:])
