"""The owner's profile: name, routine, important folders, contacts, GitHub name. Stored in ~/.jarvis/profile.json."""
from __future__ import annotations

import json
import re
import threading
from typing import Any, Dict

from .. import safety
from ..config import write_private
from . import tool

_lock = threading.Lock()
FIELDS = {"name", "language", "github"}
LIMITS = {"routine": 40, "folders": 30, "contacts": 200}
_CONTACT_NOTE_MAX = 200


def _clean(value: Any, limit: int) -> str:
    """One line, no control characters: profile text goes into the model prompt."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(value)).strip()[:limit]


def load(ctx) -> Dict[str, Any]:
    try:
        data = json.loads((ctx.home / "profile.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _save(ctx, data: Dict[str, Any]) -> None:
    write_private(ctx.home / "profile.json", json.dumps(data, indent=2, ensure_ascii=False))


def summary(ctx) -> str:
    """Profile text for the model prompt. Contacts are left out unless the brain is local."""
    p = load(ctx)
    lines = []
    if p.get("name"):
        lines.append(f"- Name: {_clean(p['name'], 40)}")
    if p.get("language"):
        lines.append(f"- Language: {_clean(p['language'], 40)}")
    if p.get("github"):
        lines.append(f"- GitHub username: {_clean(p['github'], 40)}")
    for r in p.get("routine", [])[:LIMITS["routine"]]:
        lines.append(f"- Routine {_clean(r.get('time', ''), 10)}: {_clean(r.get('what', ''), 100)}")
    for f in p.get("folders", [])[:LIMITS["folders"]]:
        lines.append(f"- Folder '{_clean(f.get('label', ''), 40)}': {_clean(f.get('path', ''), 200)}")
    if ctx.private_data_ok():
        for c in p.get("contacts", [])[:LIMITS["contacts"]]:
            note = f" ({_clean(c.get('note', ''), _CONTACT_NOTE_MAX)})" if c.get("note") else ""
            lines.append(f"- Contact: {_clean(c.get('name', ''), 60)}{note}")
    return "\n".join(lines) or "(profile is empty)"


@tool("set_profile", "Save a basic fact about the owner. field is one of: name, language, github (GitHub username).",
      {"field": "name | language | github", "value": "the value"})
def set_profile(ctx, field, value):
    field = str(field).strip().lower()
    if field not in FIELDS:
        return f"ERROR: field must be one of {', '.join(sorted(FIELDS))}."
    value = _clean(value, 60)
    if not value:
        return "ERROR: the value is empty."
    if field == "github" and not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", value):
        return "ERROR: that is not a valid GitHub username."
    with _lock:
        data = load(ctx)
        data[field] = value
        _save(ctx, data)
    return f"Saved {field}: {value}"


@tool("add_routine", "Add something to the owner's daily routine, e.g. time='07:00', what='gym'.",
      {"time": "time of day, e.g. 07:00", "what": "the activity"})
def add_routine(ctx, time, what):
    time_s, what_s = _clean(time, 10), _clean(what, 100)
    if not time_s or not what_s:
        return "ERROR: need both a time and an activity."
    with _lock:
        data = load(ctx)
        items = data.setdefault("routine", [])
        if len(items) >= LIMITS["routine"]:
            return "ERROR: the routine list is full. Remove something first."
        items.append({"time": time_s, "what": what_s})
        _save(ctx, data)
    return f"Added to your routine: {time_s} {what_s}"


def _folder_check(ctx, args):
    safety.resolve_path(str(args.get("path", "")), ctx.roots(), ctx.home)  # raises PermissionError if not allowed
    return safety.SAFE, "Save a folder"


@tool("add_folder", "Save an important folder under a short label, e.g. label='resume', path='~/Documents/Resume'.",
      {"label": "short name", "path": "folder path"}, checker=_folder_check)
def add_folder(ctx, label, path):
    label_s = _clean(label, 40).lower()
    resolved = safety.resolve_path(str(path), ctx.roots(), ctx.home)
    if not label_s:
        return "ERROR: need a label."
    with _lock:
        data = load(ctx)
        items = [f for f in data.setdefault("folders", []) if f.get("label") != label_s]
        if len(items) >= LIMITS["folders"]:
            return "ERROR: the folder list is full. Remove something first."
        items.append({"label": label_s, "path": str(resolved)})
        data["folders"] = items
        _save(ctx, data)
    return f"Saved folder '{label_s}': {resolved}"


@tool("add_contact", "Save a contact's name and a short note (relationship, nickname). Never store passwords here.",
      {"name": "person's name", "note": "short note, optional"})
def add_contact(ctx, name, note=""):
    name_s, note_s = _clean(name, 60), _clean(note, _CONTACT_NOTE_MAX)
    if not name_s:
        return "ERROR: need a name."
    if re.search(r"(?i)\b(?:password|passcode|otp|cvv|pin)\b", note_s):
        return "ERROR: I do not store passwords or codes. Keep those in a password manager."
    with _lock:
        data = load(ctx)
        items = [c for c in data.setdefault("contacts", []) if str(c.get("name", "")).lower() != name_s.lower()]
        if len(items) >= LIMITS["contacts"]:
            return "ERROR: the contact list is full."
        items.append({"name": name_s, "note": note_s})
        data["contacts"] = items
        _save(ctx, data)
    return f"Saved contact {name_s}."


@tool("profile_show", "Show what Jarvis knows about the owner: name, routine, folders, GitHub username, contacts.",
      readonly=True)
def profile_show(ctx):
    if not load(ctx):
        return "The profile is empty. Tell me your name, routine, important folders or GitHub username."
    text = summary(ctx)
    if not ctx.private_data_ok() and load(ctx).get("contacts"):
        text += "\n(Contacts are hidden because a remote AI server is configured.)"
    return text


@tool("profile_remove", "Remove an entry from the profile. kind is one of: routine, folder, contact. key is the time, label or name.",
      {"kind": "routine | folder | contact", "key": "the time, label or name to remove"}, risk=safety.CONFIRM)
def profile_remove(ctx, kind, key):
    field_of = {"routine": ("routine", "time"), "folder": ("folders", "label"), "contact": ("contacts", "name")}
    kind = str(kind).strip().lower()
    if kind not in field_of:
        return "ERROR: kind must be routine, folder or contact."
    list_name, id_field = field_of[kind]
    key_s = _clean(key, 60).lower()
    with _lock:
        data = load(ctx)
        items = data.get(list_name, [])
        kept = [i for i in items if str(i.get(id_field, "")).lower() != key_s]
        if len(kept) == len(items):
            return f"I found no {kind} called '{key}'."
        data[list_name] = kept
        _save(ctx, data)
    return f"Removed {kind} '{key}'."
