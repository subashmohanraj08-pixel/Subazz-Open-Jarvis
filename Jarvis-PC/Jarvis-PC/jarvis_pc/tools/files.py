"""File tools. Every path goes through safety.resolve_path (folder sandbox + protected locations)."""
from __future__ import annotations

import fnmatch
import os
import shutil
import time
from pathlib import Path

from .. import platform_ops as P
from .. import safety
from ..safety import CONFIRM, SAFE
from . import tool

_SKIP_DIRS = {"node_modules", ".git", "appdata", "$recycle.bin", "__pycache__", "library", ".cache", "venv", ".venv"}
_RUNNABLE = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".scr", ".lnk", ".sh", ".command", ".app", ".jar", ".js"}
MAX_WRITE = 200_000


def _p(ctx, raw) -> Path:
    return safety.resolve_path(str(raw), ctx.roots(), ctx.home)


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


@tool("list_dir", "List the files and folders inside a folder. Accepts shortcuts like downloads, desktop, documents.",
      {"path": "folder path or shortcut"}, readonly=True)
def list_dir(ctx, path="~"):
    folder = _p(ctx, path)
    if not folder.is_dir():
        return f"{folder} is not a folder."
    entries = sorted(folder.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    entries = [e for e in entries if not safety.is_sensitive(e, ctx.home)]
    lines = [f"{folder} ({len(entries)} items)"]
    for e in entries[:80]:
        try:
            lines.append(f"[dir]  {e.name}/" if e.is_dir() else f"{_size(e.stat().st_size):>9}  {e.name}")
        except OSError:
            lines.append(f"?  {e.name}")
    if len(entries) > 80:
        lines.append(f"... and {len(entries) - 80} more")
    return "\n".join(lines)


@tool("find_files", "Search for files by name. Wildcards allowed (*.pdf). Searches your home folder by default.",
      {"pattern": "file name or wildcard", "root": "folder to search in (optional)"}, readonly=True)
def find_files(ctx, pattern, root="~"):
    base = _p(ctx, root)
    pat = str(pattern).strip().lower()
    if not any(c in pat for c in "*?["):
        pat = f"*{pat}*"
    hits, deadline = [], time.time() + 8
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIRS and not d.startswith(".")
                       and not safety.is_sensitive(Path(dirpath) / d, ctx.home)]
        for name in filenames:
            if fnmatch.fnmatch(name.lower(), pat):
                full = Path(dirpath) / name
                if not safety.is_sensitive(full, ctx.home):
                    hits.append(str(full))
        if len(hits) >= 30 or time.time() > deadline:
            break
    if not hits:
        return f"No files matching '{pattern}' under {base}."
    note = " (stopped early, narrow the search for more)" if len(hits) >= 30 or time.time() > deadline else ""
    return f"{len(hits)} match(es){note}:\n" + "\n".join(hits)


@tool("read_file", "Read a text file (first part only).", {"path": "file path", "max_chars": "default 4000"}, readonly=True)
def read_file(ctx, path, max_chars=4000):
    f = _p(ctx, path)
    if not f.is_file():
        return f"{f} is not a file."
    try:
        limit = max(100, min(int(max_chars), 20000))
    except (TypeError, ValueError):
        limit = 4000
    data = f.read_bytes()[:200_000]
    if b"\x00" in data[:2000]:
        return f"{f.name} looks like a binary file ({_size(f.stat().st_size)}); not showing it."
    text = data.decode("utf-8", errors="replace")
    return text[:limit] + (f"\n... (cut at {limit} characters)" if len(text) > limit else "")


def _write_check(ctx, args):
    target = _p(ctx, args.get("path", ""))
    if target.is_dir():
        raise PermissionError(f"{target} is a folder")
    content = str(args.get("content", ""))
    if len(content) > MAX_WRITE:
        raise PermissionError("content is too large")
    verb = "Append to" if str(args.get("append", "")).lower() in ("true", "1", "yes") else (
        "Overwrite" if target.exists() else "Create")
    note = " (script/program file)" if target.suffix.lower() in _RUNNABLE else ""
    return CONFIRM, f"{verb} {target}{note} with {len(content)} characters"


@tool("write_file", "Create or overwrite a text file (asks you first).",
      {"path": "file path", "content": "text to write", "append": "true to add to the end instead"},
      risk=CONFIRM, checker=_write_check)
def write_file(ctx, path, content, append="false"):
    target = _p(ctx, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if str(append).lower() in ("true", "1", "yes") else "w"
    with open(target, mode, encoding="utf-8") as f:
        f.write(str(content))
    return f"Wrote {len(str(content))} characters to {target}"


@tool("make_dir", "Create a folder.", {"path": "folder path"})
def make_dir(ctx, path):
    target = _p(ctx, path)
    target.mkdir(parents=True, exist_ok=True)
    return f"Folder ready: {target}"


def _move_check(ctx, args):
    src, dst = _p(ctx, args.get("src", "")), _p(ctx, args.get("dst", ""))
    if not src.exists():
        raise PermissionError(f"{src} does not exist")
    if dst.exists():
        raise PermissionError(f"{dst} already exists; Jarvis will not overwrite it")
    return CONFIRM, f"Move {src} to {dst}"


@tool("move_file", "Move or rename a file or folder (never overwrites).", {"src": "from path", "dst": "to path"},
      risk=CONFIRM, checker=_move_check)
def move_file(ctx, src, dst):
    s, d = _p(ctx, src), _p(ctx, dst)
    d.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(s), str(d))
    return f"Moved {s} to {d}"


def _trash_check(ctx, args):
    target = _p(ctx, args.get("path", ""))
    if not target.exists():
        raise PermissionError(f"{target} does not exist")
    if target in ctx.roots() or target == Path.home().resolve():
        raise PermissionError("will not delete a top-level folder")
    return CONFIRM, f"Move {target} to Jarvis's trash (recoverable)"


@tool("trash_file", "Delete a file or folder by moving it to Jarvis's trash, so it can be restored.",
      {"path": "file or folder path"}, risk=CONFIRM, checker=_trash_check)
def trash_file(ctx, path):
    target = _p(ctx, path)
    trash = ctx.home / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    dest = trash / f"{time.strftime('%Y%m%d_%H%M%S')}_{target.name}"
    shutil.move(str(target), str(dest))
    return f"Moved {target.name} to the trash ({dest}). Move it back from there to restore it."


def _open_check(ctx, args):
    target = _p(ctx, args.get("path", ""))
    if target.suffix.lower() in _RUNNABLE:
        return CONFIRM, f"Open {target} (this is a program/script and will run)"
    return SAFE, f"Open {target}"


@tool("open_path", "Open a file or folder with its default app (documents, photos, folders...).",
      {"path": "file or folder path or shortcut like downloads"}, checker=_open_check)
def open_path(ctx, path):
    target = _p(ctx, path)
    if not target.exists():
        return f"{target} does not exist."
    if P.IS_WIN:
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif P.IS_MAC:
        P.spawn(["open", str(target)])
    else:
        P.spawn(["xdg-open", str(target)])
    return f"Opened {target}"
