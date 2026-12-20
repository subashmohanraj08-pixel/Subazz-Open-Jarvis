"""Timers and reminders. They live inside the running Jarvis process."""
from __future__ import annotations

import itertools
import threading
import time

from .. import platform_ops as P
from . import tool

_timers = {}
_ids = itertools.count(1)
_lock = threading.Lock()


def _num(value) -> float:
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 0.0


def _fmt(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return " ".join(p for p in (f"{h}h" if h else "", f"{m}m" if m else "", f"{s}s" if s or not (h or m) else "") if p)


@tool("set_timer", "Set a timer or reminder. Jarvis notifies you when it ends.",
      {"seconds": "seconds", "minutes": "minutes", "hours": "hours", "label": "what it is for"})
def set_timer(ctx, seconds=0, minutes=0, hours=0, label="Timer"):
    total = _num(seconds) + _num(minutes) * 60 + _num(hours) * 3600
    if not 1 <= total <= 86400:
        return "ERROR: a timer must be between 1 second and 24 hours."
    label = str(label).strip()[:80] or "Timer"
    tid = next(_ids)

    def fire():
        with _lock:
            _timers.pop(tid, None)
        ctx.push_event("timer", f"{label} is done")
        P.notify("Jarvis", f"{label} is done")

    timer = threading.Timer(total, fire)
    timer.daemon = True
    with _lock:
        _timers[tid] = (timer, label, time.time() + total)
    timer.start()
    return f"Timer #{tid} set for {_fmt(total)}: {label}."


@tool("list_timers", "List running timers.", readonly=True)
def list_timers(ctx):
    with _lock:
        items = sorted(_timers.items())
    if not items:
        return "No timers running."
    return "\n".join(f"#{tid}  {label}  ({_fmt(due - time.time())} left)" for tid, (_, label, due) in items)


@tool("cancel_timer", "Cancel a timer by its number.", {"id": "timer number"})
def cancel_timer(ctx, id):
    try:
        tid = int(id)
    except (TypeError, ValueError):
        return "ERROR: id must be a number."
    with _lock:
        entry = _timers.pop(tid, None)
    if not entry:
        return f"No timer #{tid}."
    entry[0].cancel()
    return f"Cancelled timer #{tid}."
