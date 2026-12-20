"""Tools that control the machine itself: apps, sound, screen, power."""
from __future__ import annotations

import time
from pathlib import Path

from .. import platform_ops as P
from ..safety import CONFIRM
from . import tool


def _int(value, default=None):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


@tool("open_app", "Open an application by name, e.g. chrome, notepad, calculator, vscode, spotify, settings.",
      {"name": "application name"})
def open_app(ctx, name):
    return P.open_app(str(name))


@tool("close_app", "Ask a running application to close, e.g. chrome, spotify.", {"name": "application name"},
      risk=CONFIRM)
def close_app(ctx, name):
    return P.close_app(str(name))


@tool("volume", "Change the speaker volume.",
      {"action": "up | down | mute | unmute | set", "level": "0-100, only with action=set"})
def volume(ctx, action, level=None):
    action = str(action).strip().lower()
    if action not in ("up", "down", "mute", "unmute", "set"):
        return "ERROR: action must be up, down, mute, unmute or set."
    if action == "set":
        level = _int(level)
        if level is None or not 0 <= level <= 100:
            return "ERROR: level must be a number from 0 to 100."
    return P.volume(action, level)


@tool("media", "Control music/video playback.", {"action": "play_pause | next | previous | stop"})
def media(ctx, action):
    action = str(action).strip().lower().replace("-", "_").replace(" ", "_")
    if action in ("play", "pause", "resume"):
        action = "play_pause"
    if action not in ("play_pause", "next", "previous", "stop"):
        return "ERROR: action must be play_pause, next, previous or stop."
    return P.media(action)


@tool("brightness", "Set the screen brightness (laptop screens).", {"level": "0-100"})
def brightness(ctx, level):
    level = _int(level)
    if level is None or not 0 <= level <= 100:
        return "ERROR: level must be a number from 0 to 100."
    return P.brightness(level)


@tool("lock_screen", "Lock the computer screen.")
def lock_screen(ctx):
    return P.lock()


@tool("screenshot", "Take a screenshot of the whole screen and save it to the Pictures/Jarvis folder.")
def screenshot(ctx):
    pictures = Path.home() / "Pictures"
    folder = (pictures if pictures.exists() else Path.home()) / "Jarvis"
    path = folder / time.strftime("screenshot_%Y%m%d_%H%M%S.png")
    try:
        return f"Screenshot saved to {P.screenshot(path)}"
    except RuntimeError as e:
        return f"Could not take a screenshot: {e}"


def format_info(info: dict) -> str:
    lines = [f"{info['host']}, {info['os']}"]
    if info.get("cpu") is not None:
        lines.append(f"CPU: {info['cpu']}% busy across {info['cores']} cores")
    else:
        lines.append(f"CPU: {info['cores']} cores (usage needs psutil: pip install psutil)")
    if info.get("ram_percent") is not None:
        used, total = info.get("ram_used_gb"), info.get("ram_total_gb")
        lines.append(f"Memory: {info['ram_percent']}% used ({used} of {total} GB)")
    if info.get("battery") is not None:
        lines.append(f"Battery: {info['battery']}% ({'charging' if info.get('plugged') else 'on battery'})")
    else:
        lines.append("Battery: none detected")
    if info.get("disk_percent") is not None:
        lines.append(f"Disk: {info['disk_percent']}% used, {info['disk_free_gb']} GB free")
    if info.get("uptime_h") is not None:
        lines.append(f"Uptime: {info['uptime_h']} hours")
    return "\n".join(lines)


@tool("system_info", "Report CPU, memory, battery, disk and uptime.", readonly=True)
def system_info(ctx):
    return format_info(P.system_info())


@tool("clipboard_read", "Read the text currently on the clipboard.", risk=CONFIRM)
def clipboard_read(ctx):
    return P.clipboard_get()


@tool("clipboard_write", "Put text on the clipboard.", {"text": "text to copy"})
def clipboard_write(ctx, text):
    return P.clipboard_set(str(text))


@tool("notify", "Show a desktop notification.", {"title": "short title", "message": "message"})
def notify(ctx, title, message):
    P.notify(str(title), str(message))
    return "Notification sent."


def _power_check(ctx, args):
    action = str(args.get("action", "")).strip().lower()
    if action not in ("shutdown", "restart", "sleep", "logout", "cancel"):
        raise PermissionError("action must be shutdown, restart, sleep, logout or cancel")
    if action == "cancel":
        return "safe", "Cancel the pending shutdown"
    return CONFIRM, f"{action.capitalize()} this computer"


@tool("power", "Shut down, restart, sleep or log out. Shutdown/restart wait about 30 seconds so they can be cancelled.",
      {"action": "shutdown | restart | sleep | logout | cancel"}, risk=CONFIRM, checker=_power_check)
def power(ctx, action):
    return P.power(str(action).strip().lower())
