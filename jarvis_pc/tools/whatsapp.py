"""WhatsApp: search chats the owner exported (WhatsApp > Chat > Export chat). Nothing is fetched from WhatsApp itself.

Imported chats are copied to ~/.jarvis/whatsapp/ and only ever shown to a model that runs on this computer.
"""
from __future__ import annotations

import json
import re
import threading
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

from .. import safety
from ..config import write_private
from . import tool

MAX_BYTES = 20 * 1024 * 1024
MAX_MESSAGES = 200_000
_lock = threading.Lock()

# Android: "20/12/2026, 12:14 pm - Name: text"   iPhone: "[20/12/26, 12:14:33] Name: text"
_LINE = re.compile(
    r"^[\u200e\u200f\u202a-\u202e]*\[?(\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}),?\s+"
    r"(\d{1,2}[:.]\d{2}(?::\d{2})?(?:[\s\u202f\u00a0]*[AaPp]\.?[Mm]\.?)?)\]?\s*(?:-\s*)?(.*)$"
)
_PRIVATE_MSG = "WhatsApp chats are hidden because a remote AI server is configured. Switch to a local model (Ollama) or offline mode."


def parse_export(text: str) -> List[Dict[str, str]]:
    """Turn an exported chat into [{date, time, sender, text}]. Lines without a timestamp continue the last message."""
    messages: List[Dict[str, str]] = []
    for line in text.splitlines():
        m = _LINE.match(line)
        if m:
            date, clock, rest = m.group(1), re.sub(r"[\s\u202f\u00a0]+", " ", m.group(2)).strip(), m.group(3)
            sender, sep, body = rest.partition(": ")
            if not sep:  # "Messages and calls are end-to-end encrypted", "X joined", ...
                sender, body = "", rest
            messages.append({"date": date, "time": clock, "sender": sender.strip(), "text": body})
            if len(messages) >= MAX_MESSAGES:
                break
        elif messages and line.strip():
            messages[-1]["text"] += "\n" + line
    return messages


def _dir(ctx) -> Path:
    d = ctx.home / "whatsapp"
    d.mkdir(exist_ok=True)
    return d


def _chat_name(raw: str) -> str:
    name = re.sub(r"^WhatsApp Chat (?:with|-)\s*", "", Path(raw).stem, flags=re.I)
    name = re.sub(r"[^\w .-]", "", name).strip(". ")[:60]
    return name or "chat"


def _read_export(path: Path) -> str:
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("that file is bigger than 20 MB")
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            names = [i for i in z.infolist() if i.filename.lower().endswith(".txt") and not i.filename.startswith("__MACOSX")]
            if not names:
                raise ValueError("no .txt chat inside the zip")
            info = names[0]
            if info.file_size > MAX_BYTES:
                raise ValueError("the chat inside the zip is bigger than 20 MB")
            data = z.read(info)
    else:
        data = path.read_bytes()
    return data.decode("utf-8-sig", errors="replace")


def _check_import(ctx, args):
    if not ctx.private_data_ok():
        raise PermissionError(_PRIVATE_MSG)
    path = safety.resolve_path(str(args.get("path", "")), ctx.roots(), ctx.home)
    return safety.CONFIRM, f"Copy the WhatsApp chat '{path.name}' into Jarvis's private storage"


@tool("whatsapp_import", "Import an exported WhatsApp chat (.txt or .zip) so it can be searched.",
      {"path": "path to the exported file", "name": "chat name, optional"}, checker=_check_import)
def whatsapp_import(ctx, path, name=""):
    if not ctx.private_data_ok():
        return _PRIVATE_MSG
    src = safety.resolve_path(str(path), ctx.roots(), ctx.home)
    if src.suffix.lower() not in (".txt", ".zip") or not src.is_file():
        return "ERROR: give me the exported .txt or .zip file."
    try:
        messages = parse_export(_read_export(src))
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        return f"ERROR: could not read the export ({e})."
    if not messages:
        return "ERROR: I found no messages. Is this a WhatsApp export?"
    chat = _chat_name(name or src.name)
    with _lock:
        write_private(_dir(ctx) / f"{chat}.json", json.dumps({"chat": chat, "messages": messages}, ensure_ascii=False))
    return f"Imported {len(messages)} messages into chat '{chat}'."


def _load_chats(ctx) -> Dict[str, List[Dict[str, str]]]:
    chats = {}
    for f in sorted(_dir(ctx).glob("*.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            chats[str(data.get("chat", f.stem))] = list(data.get("messages", []))
        except (OSError, ValueError):
            continue
    return chats


@tool("whatsapp_chats", "List the WhatsApp chats that were imported.", readonly=True)
def whatsapp_chats(ctx):
    if not ctx.private_data_ok():
        return _PRIVATE_MSG
    chats = _load_chats(ctx)
    if not chats:
        return "No WhatsApp chats imported yet. Export a chat from WhatsApp and ask me to import the file."
    return "\n".join(f"{name}: {len(msgs)} messages, {msgs[0]['date']} to {msgs[-1]['date']}"
                     for name, msgs in chats.items() if msgs)


@tool("whatsapp_search", "Search imported WhatsApp chats. Leave query empty to get the latest messages.",
      {"query": "words to find (optional)", "chat": "chat name (optional)", "limit": "how many, default 10"}, readonly=True)
def whatsapp_search(ctx, query="", chat="", limit=10):
    if not ctx.private_data_ok():
        return _PRIVATE_MSG
    chats = _load_chats(ctx)
    if not chats:
        return "No WhatsApp chats imported yet."
    try:
        n = max(1, min(int(limit), 30))
    except (TypeError, ValueError):
        n = 10
    chat_l, q = str(chat).strip().lower(), str(query).strip().lower()
    hits: List[tuple] = []
    for name, msgs in chats.items():
        if chat_l and chat_l not in name.lower():
            continue
        for m in msgs:
            if not q or q in m["text"].lower() or q in m["sender"].lower():
                hits.append((name, m))
    if not hits:
        return "Nothing matched."
    out = []
    for name, m in hits[-n:]:
        who = f"{m['sender']}: " if m["sender"] else ""
        out.append(f"[{name}] {m['date']} {m['time']}  {who}{m['text'][:300]}")
    more = f"\n({len(hits) - n} older matches not shown)" if len(hits) > n else ""
    return "\n".join(out) + more
