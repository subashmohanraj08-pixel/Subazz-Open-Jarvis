"""Is the background assistant running? A heartbeat file answers that and lets `voice --stop` find it."""
from __future__ import annotations

import json
import os
import signal
import sys
import time
from typing import Optional

from ..config import home_dir, write_private

FRESH = 20   # seconds


def _file():
    return home_dir() / "voice.json"


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return bool(ok) and code.value == 259             # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def beat(mode: str = "") -> None:
    try:
        write_private(_file(), json.dumps({"pid": os.getpid(), "time": time.time(), "mode": mode}))
    except OSError:
        pass          # a busy file for one beat must never stop the assistant


def clear() -> None:
    try:
        _file().unlink()
    except OSError:
        pass


def running(now: Optional[float] = None) -> Optional[dict]:
    """The heartbeat of a live assistant, or None. A stale file left by a crash does not count."""
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        pid, stamp = int(data["pid"]), float(data["time"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if (now if now is not None else time.time()) - stamp > FRESH or not pid_alive(pid):
        return None
    return data


def stop(wait: float = 4.0) -> bool:
    """Ask the running assistant to quit. Only a process with a fresh heartbeat is ever signalled."""
    data = running()
    if not data:
        return False
    try:
        os.kill(int(data["pid"]), signal.SIGTERM)
    except OSError:
        pass
    end = time.time() + wait
    while time.time() < end and pid_alive(int(data["pid"])):
        time.sleep(0.2)
    if not pid_alive(int(data["pid"])):
        clear()                                   # still alive means still running: keep its heartbeat
    return True
