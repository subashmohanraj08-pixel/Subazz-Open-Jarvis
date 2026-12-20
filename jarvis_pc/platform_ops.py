"""OS adapters. The only module that knows how Windows, macOS and Linux differ."""
from __future__ import annotations

import base64
import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:  # optional: pip install psutil for richer stats
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None

SYSTEM = platform.system()
IS_WIN = SYSTEM == "Windows"
IS_MAC = SYSTEM == "Darwin"
IS_LINUX = SYSTEM == "Linux"
_NO_WINDOW = 0x08000000 if IS_WIN else 0


# --------------------------------------------------------------------------- helpers
def run(cmd, timeout: int = 20, shell: bool = False, cwd: Optional[str] = None) -> Tuple[int, str]:
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, shell=shell,
                            cwd=cwd, errors="replace", creationflags=_NO_WINDOW)
    except FileNotFoundError:
        name = cmd if isinstance(cmd, str) else cmd[0]
        return 127, f"command not found: {name}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except OSError as e:
        return 126, str(e)
    return cp.returncode, ((cp.stdout or "") + (cp.stderr or "")).strip()


def spawn(cmd) -> None:
    """Start a program and do not wait for it."""
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=_NO_WINDOW, start_new_session=not IS_WIN)


def powershell(script: str, timeout: int = 20) -> Tuple[int, str]:
    return run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=timeout)


def osascript(script: str, timeout: int = 15) -> Tuple[int, str]:
    return run(["osascript", "-e", script], timeout=timeout)


def which_any(names) -> Optional[str]:
    for n in ([names] if isinstance(names, str) else names):
        if shutil.which(n):
            return n
    return None


# --------------------------------------------------------------------------- apps
_APPS: Dict[str, Dict[str, Any]] = {
    "win": {
        "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint",
        "explorer": "explorer", "file explorer": "explorer", "files": "explorer",
        "cmd": "cmd", "command prompt": "cmd", "terminal": "wt", "powershell": "powershell",
        "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "firefox": "firefox",
        "vscode": "code", "vs code": "code", "code": "code", "word": "winword", "excel": "excel",
        "powerpoint": "powerpnt", "settings": "ms-settings:", "task manager": "taskmgr",
        "spotify": "spotify", "vlc": "vlc", "whatsapp": "whatsapp:", "camera": "microsoft.windows.camera:",
        "store": "ms-windows-store:", "snipping tool": "snippingtool", "control panel": "control",
        "clock": "ms-clock:",
    },
    "mac": {
        "notepad": "TextEdit", "textedit": "TextEdit", "calculator": "Calculator", "calc": "Calculator",
        "chrome": "Google Chrome", "google chrome": "Google Chrome", "safari": "Safari",
        "firefox": "Firefox", "edge": "Microsoft Edge", "vscode": "Visual Studio Code",
        "vs code": "Visual Studio Code", "code": "Visual Studio Code", "terminal": "Terminal",
        "finder": "Finder", "files": "Finder", "settings": "System Settings", "spotify": "Spotify",
        "word": "Microsoft Word", "excel": "Microsoft Excel", "powerpoint": "Microsoft PowerPoint",
        "music": "Music", "notes": "Notes", "vlc": "VLC",
    },
    "linux": {
        "calculator": ["gnome-calculator", "kcalc", "galculator", "mate-calc"],
        "calc": ["gnome-calculator", "kcalc", "galculator", "mate-calc"],
        "terminal": ["gnome-terminal", "konsole", "xfce4-terminal", "x-terminal-emulator", "xterm"],
        "files": ["nautilus", "dolphin", "thunar", "nemo", "pcmanfm"],
        "file manager": ["nautilus", "dolphin", "thunar", "nemo", "pcmanfm"],
        "chrome": ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"],
        "firefox": ["firefox"], "edge": ["microsoft-edge"],
        "vscode": ["code"], "vs code": ["code"], "code": ["code"],
        "notepad": ["gedit", "kate", "mousepad", "xed", "gnome-text-editor"],
        "text editor": ["gedit", "kate", "mousepad", "xed", "gnome-text-editor"],
        "settings": ["gnome-control-center", "systemsettings", "xfce4-settings-manager"],
        "spotify": ["spotify"], "vlc": ["vlc"],
    },
}
_APP_NAME_OK = re.compile(r"^[\w .+\-]{1,40}$")


def _plat() -> str:
    return "win" if IS_WIN else "mac" if IS_MAC else "linux"


def open_app(name: str) -> str:
    name = (name or "").strip()
    target = _APPS[_plat()].get(name.lower())
    if target is None:
        if not _APP_NAME_OK.match(name):
            return f"Refusing to open '{name}'. App names may only use letters, numbers, spaces, dots, + and -."
        target = name
    if IS_WIN:
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return f"Opened {name}."
        except OSError as e:
            return f"Could not open '{name}': {e}"
    if IS_MAC:
        rc, out = run(["open", "-a", target])
        return f"Opened {name}." if rc == 0 else f"Could not open '{name}': {out}"
    exe = which_any(target)
    if not exe:
        return f"Could not find an app called '{name}' on this system."
    spawn([exe])
    return f"Opened {name}."


_PROCESS_NAMES = {
    "calculator": "CalculatorApp.exe", "calc": "CalculatorApp.exe", "notepad": "notepad.exe",
    "chrome": "chrome.exe", "google chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe",
    "vscode": "Code.exe", "vs code": "Code.exe", "code": "Code.exe", "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE", "powerpoint": "POWERPNT.EXE", "spotify": "Spotify.exe", "vlc": "vlc.exe",
    "paint": "mspaint.exe", "task manager": "Taskmgr.exe", "terminal": "WindowsTerminal.exe",
}
_PROTECTED = {
    "explorer", "winlogon", "csrss", "svchost", "lsass", "services", "system", "smss", "wininit", "dwm",
    "systemd", "init", "launchd", "finder", "python", "python3", "pythonw", "py", "sshd", "login",
}


def close_app(name: str) -> str:
    name = (name or "").strip()
    if not _APP_NAME_OK.match(name):
        return f"Refusing to close '{name}'."
    base = re.sub(r"\.exe$", "", name.lower())
    if base in _PROTECTED:
        return f"'{name}' is a protected system process; Jarvis will not close it."
    if IS_WIN:
        exe = _PROCESS_NAMES.get(name.lower(), name if name.lower().endswith(".exe") else name + ".exe")
        rc, out = run(["taskkill", "/IM", exe])
        return f"Asked {name} to close." if rc == 0 else f"Could not close {name}: {out}"
    if IS_MAC:
        rc, out = osascript(f'tell application "{_APPS["mac"].get(name.lower(), name)}" to quit')
        return f"Asked {name} to quit." if rc == 0 else f"Could not quit {name}: {out}"
    rc, out = run(["pkill", "-x", name])
    return f"Asked {name} to close." if rc == 0 else f"No running process named '{name}' found."


# --------------------------------------------------------------------------- sound & media
_VK = {"mute": 0xAD, "down": 0xAE, "up": 0xAF, "next": 0xB0, "previous": 0xB1, "stop": 0xB2, "play_pause": 0xB3}


def _win_key(vk: int, times: int = 1) -> None:
    import ctypes
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    for _ in range(times):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)
        time.sleep(0.01)


def volume(action: str, level: Optional[int] = None) -> str:
    if IS_WIN:
        if action == "up":
            _win_key(_VK["up"], 5)
            return "Volume up."
        if action == "down":
            _win_key(_VK["down"], 5)
            return "Volume down."
        if action in ("mute", "unmute"):
            _win_key(_VK["mute"])
            return "Toggled mute."
        _win_key(_VK["down"], 50)  # each key press is 2%, so go to 0 then climb
        _win_key(_VK["up"], int(level or 0) // 2)
        return f"Volume set to about {level}%."
    if IS_MAC:
        if action in ("up", "down"):
            rc, cur = osascript("output volume of (get volume settings)")
            now = int(cur) if rc == 0 and cur.isdigit() else 50
            level = max(0, min(100, now + (10 if action == "up" else -10)))
            action = "set"
        if action == "set":
            osascript(f"set volume output volume {level}")
            return f"Volume set to {level}%."
        osascript("set volume with output muted" if action == "mute" else "set volume without output muted")
        return "Muted." if action == "mute" else "Unmuted."
    if shutil.which("pactl"):
        sink = "@DEFAULT_SINK@"
        cmds = {
            "up": ["pactl", "set-sink-volume", sink, "+10%"], "down": ["pactl", "set-sink-volume", sink, "-10%"],
            "mute": ["pactl", "set-sink-mute", sink, "1"], "unmute": ["pactl", "set-sink-mute", sink, "0"],
            "set": ["pactl", "set-sink-volume", sink, f"{level}%"],
        }
    elif shutil.which("amixer"):
        cmds = {
            "up": ["amixer", "-q", "sset", "Master", "10%+"], "down": ["amixer", "-q", "sset", "Master", "10%-"],
            "mute": ["amixer", "-q", "sset", "Master", "mute"], "unmute": ["amixer", "-q", "sset", "Master", "unmute"],
            "set": ["amixer", "-q", "sset", "Master", f"{level}%"],
        }
    else:
        return "No volume control found (install pulseaudio-utils or alsa-utils)."
    rc, out = run(cmds[action])
    return f"Volume {action}." if rc == 0 else f"Volume change failed: {out}"


def media(action: str) -> str:
    if IS_WIN:
        _win_key(_VK[action])
        return f"Media: {action.replace('_', ' ')}."
    if IS_MAC:
        verb = {"play_pause": "playpause", "next": "next track", "previous": "previous track", "stop": "pause"}[action]
        script = ('if application "Spotify" is running then\n tell application "Spotify" to ' + verb +
                  '\nelse\n tell application "Music" to ' + verb + "\nend if")
        rc, out = osascript(script)
        return f"Media: {action.replace('_', ' ')}." if rc == 0 else f"Media control failed: {out}"
    if not shutil.which("playerctl"):
        return "Media keys need 'playerctl' on Linux (sudo apt install playerctl)."
    verb = {"play_pause": "play-pause", "next": "next", "previous": "previous", "stop": "stop"}[action]
    rc, out = run(["playerctl", verb])
    return f"Media: {action.replace('_', ' ')}." if rc == 0 else f"Media control failed: {out}"


def brightness(level: int) -> str:
    level = max(0, min(100, int(level)))
    if IS_WIN:
        rc, out = powershell(f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)."
                             f"WmiSetBrightness(1,{level})")
        return f"Brightness set to {level}%." if rc == 0 else "Brightness control is not available on this display (desktop monitors usually can't)."
    if IS_LINUX and shutil.which("brightnessctl"):
        rc, out = run(["brightnessctl", "set", f"{level}%"])
        return f"Brightness set to {level}%." if rc == 0 else f"Brightness change failed: {out}"
    return "Brightness control is not supported on this system."


# --------------------------------------------------------------------------- screen, clipboard, notifications
def lock() -> str:
    if IS_WIN:
        rc, out = run(["rundll32.exe", "user32.dll,LockWorkStation"])
    elif IS_MAC:
        rc, out = run(["pmset", "displaysleepnow"])
    else:
        name = which_any(["loginctl", "xdg-screensaver", "gnome-screensaver-command"])
        args = {"loginctl": ["loginctl", "lock-session"], "xdg-screensaver": ["xdg-screensaver", "lock"],
                "gnome-screensaver-command": ["gnome-screensaver-command", "-l"]}
        rc, out = run(args[name]) if name else (127, "no screen locker found")
    return "Locked." if rc == 0 else f"Could not lock the screen: {out}"


def screenshot(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if IS_WIN:
        p = str(path).replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
            "$b=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
            "$bmp=New-Object System.Drawing.Bitmap $b.Width,$b.Height;"
            "$g=[System.Drawing.Graphics]::FromImage($bmp);"
            "$g.CopyFromScreen($b.Left,$b.Top,0,0,$bmp.Size);"
            f"$bmp.Save('{p}',[System.Drawing.Imaging.ImageFormat]::Png);"
            "$g.Dispose();$bmp.Dispose()"
        )
        rc, out = powershell(script, timeout=30)
    elif IS_MAC:
        rc, out = run(["screencapture", "-x", str(path)])
    else:
        tools = [("grim", [str(path)]), ("gnome-screenshot", ["-f", str(path)]), ("scrot", [str(path)]),
                 ("maim", [str(path)]), ("import", ["-window", "root", str(path)])]
        rc, out = 127, "no screenshot tool found (install scrot, grim or gnome-screenshot)"
        for exe, args in tools:
            if shutil.which(exe):
                rc, out = run([exe] + args, timeout=30)
                break
    if rc != 0 or not path.exists():
        raise RuntimeError(out or "screenshot failed")
    return str(path)


def clipboard_get() -> str:
    if IS_WIN:
        rc, out = powershell("Get-Clipboard -Raw")
    elif IS_MAC:
        rc, out = run(["pbpaste"])
    else:
        name = which_any(["wl-paste", "xclip", "xsel"])
        cmds = {"wl-paste": ["wl-paste", "-n"], "xclip": ["xclip", "-selection", "clipboard", "-o"],
                "xsel": ["xsel", "-b", "-o"]}
        rc, out = run(cmds[name]) if name else (127, "install xclip or wl-clipboard")
    return out if rc == 0 else f"Could not read the clipboard: {out}"


def clipboard_set(text: str) -> str:
    text = text[:8000]
    if IS_WIN:
        b64 = base64.b64encode(text.encode("utf-8")).decode()
        rc, out = powershell("Set-Clipboard -Value ([System.Text.Encoding]::UTF8.GetString("
                             f"[Convert]::FromBase64String('{b64}')))")
    elif IS_MAC:
        cp = subprocess.run(["pbcopy"], input=text, text=True, capture_output=True)
        rc, out = cp.returncode, cp.stderr
    else:
        name = which_any(["wl-copy", "xclip", "xsel"])
        cmds = {"wl-copy": ["wl-copy"], "xclip": ["xclip", "-selection", "clipboard"], "xsel": ["xsel", "-b", "-i"]}
        if not name:
            return "Could not write the clipboard: install xclip or wl-clipboard."
        cp = subprocess.run(cmds[name], input=text, text=True, capture_output=True)
        rc, out = cp.returncode, cp.stderr
    return "Copied to the clipboard." if rc == 0 else f"Could not write the clipboard: {out}"


def notify(title: str, message: str) -> None:
    title = re.sub(r"[^\w .,:;!?()\-]", "", title)[:60]
    message = re.sub(r"[^\w .,:;!?()\-]", "", message)[:200]
    try:
        if IS_WIN:
            script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
                      "$n=New-Object System.Windows.Forms.NotifyIcon;"
                      "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
                      f"$n.ShowBalloonTip(5000,'{title}','{message}',[System.Windows.Forms.ToolTipIcon]::Info);"
                      "Start-Sleep 6;$n.Dispose()")
            spawn(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
        elif IS_MAC:
            spawn(["osascript", "-e", f'display notification "{message}" with title "{title}"'])
        elif shutil.which("notify-send"):
            spawn(["notify-send", title, message])
    except OSError:
        pass


def power(action: str) -> str:
    """shutdown | restart | sleep | logout | cancel. Shutdown and restart wait 30-60 s so they can be cancelled."""
    if IS_WIN:
        cmds = {"shutdown": ["shutdown", "/s", "/t", "30", "/c", "Jarvis: shutting down"],
                "restart": ["shutdown", "/r", "/t", "30", "/c", "Jarvis: restarting"],
                "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
                "logout": ["shutdown", "/l"], "cancel": ["shutdown", "/a"]}
    elif IS_MAC:
        cmds = {"shutdown": ["osascript", "-e", 'tell app "System Events" to shut down'],
                "restart": ["osascript", "-e", 'tell app "System Events" to restart'],
                "sleep": ["pmset", "sleepnow"], "logout": ["osascript", "-e", 'tell app "System Events" to log out'],
                "cancel": ["true"]}
    else:
        cmds = {"shutdown": ["shutdown", "-P", "+1"], "restart": ["shutdown", "-r", "+1"],
                "sleep": ["systemctl", "suspend"], "logout": ["loginctl", "terminate-user", os.environ.get("USER", "")],
                "cancel": ["shutdown", "-c"]}
    rc, out = run(cmds[action])
    if rc != 0:
        return f"Power action '{action}' failed: {out}"
    wait = {"shutdown": " in about 30 seconds. Say 'cancel shutdown' to stop it.",
            "restart": " in about 30 seconds. Say 'cancel shutdown' to stop it."}.get(action, ".")
    if IS_MAC and action in ("shutdown", "restart"):
        wait = " now (macOS cannot delay this)."
    return {"cancel": "Cancelled the pending shutdown/restart."}.get(action, f"Okay: {action}{wait}")


# --------------------------------------------------------------------------- system info
def _mem_fallback() -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Return (percent, used_gb, total_gb) without psutil."""
    try:
        if IS_LINUX:
            info = {}
            for line in Path("/proc/meminfo").read_text().splitlines():
                k, _, v = line.partition(":")
                info[k] = int(v.split()[0]) * 1024
            total, avail = info["MemTotal"], info["MemAvailable"]
        elif IS_WIN:
            import ctypes

            class MEM(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong),
                            ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("aev", ctypes.c_ulonglong)]
            m = MEM()
            m.l = ctypes.sizeof(MEM)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))  # type: ignore[attr-defined]
            total, avail = m.total, m.avail
        else:
            return None, None, None
        used = total - avail
        return round(used / total * 100, 1), round(used / 2**30, 1), round(total / 2**30, 1)
    except Exception:
        return None, None, None


def _battery_fallback() -> Tuple[Optional[int], Optional[bool]]:
    try:
        if IS_LINUX:
            for bat in sorted(Path("/sys/class/power_supply").glob("BAT*")):
                pct = int((bat / "capacity").read_text())
                status = (bat / "status").read_text().strip().lower()
                return pct, status in ("charging", "full")
        elif IS_WIN:
            import ctypes

            class POWER(ctypes.Structure):
                _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("pct", ctypes.c_ubyte),
                            ("sys", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
            s = POWER()
            ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))  # type: ignore[attr-defined]
            if s.pct != 255 and s.flag != 128:
                return int(s.pct), s.ac == 1
        elif IS_MAC:
            rc, out = run(["pmset", "-g", "batt"])
            m = re.search(r"(\d+)%", out)
            if rc == 0 and m:
                return int(m.group(1)), "AC Power" in out
    except Exception:
        pass
    return None, None


def _cpu_fallback() -> Optional[float]:
    if not IS_LINUX:
        return None
    try:
        def sample():
            vals = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
            return vals[3] + vals[4], sum(vals)
        i1, t1 = sample()
        time.sleep(0.2)
        i2, t2 = sample()
        return round((1 - (i2 - i1) / max(1, t2 - t1)) * 100, 1)
    except Exception:
        return None


def _uptime_hours() -> Optional[float]:
    try:
        if psutil:
            return round((time.time() - psutil.boot_time()) / 3600, 1)
        if IS_LINUX:
            return round(float(Path("/proc/uptime").read_text().split()[0]) / 3600, 1)
        if IS_WIN:
            import ctypes
            return round(ctypes.windll.kernel32.GetTickCount64() / 3.6e6, 1)  # type: ignore[attr-defined]
    except Exception:
        pass
    return None


def system_info(cpu_interval: Optional[float] = 0.3) -> Dict[str, Any]:
    info: Dict[str, Any] = {"os": platform.platform(), "host": platform.node(), "cores": os.cpu_count(),
                            "cpu": None, "ram_percent": None, "ram_used_gb": None, "ram_total_gb": None,
                            "battery": None, "plugged": None, "uptime_h": _uptime_hours(), "psutil": psutil is not None}
    if psutil:
        try:
            info["cpu"] = psutil.cpu_percent(interval=cpu_interval)
            vm = psutil.virtual_memory()
            info.update(ram_percent=vm.percent, ram_used_gb=round(vm.used / 2**30, 1), ram_total_gb=round(vm.total / 2**30, 1))
            bat = psutil.sensors_battery()
            if bat is not None:
                info.update(battery=int(bat.percent), plugged=bool(bat.power_plugged))
        except Exception:
            pass
    if info["cpu"] is None and cpu_interval is not None:
        info["cpu"] = _cpu_fallback()
    if info["ram_percent"] is None:
        info["ram_percent"], info["ram_used_gb"], info["ram_total_gb"] = _mem_fallback()
    if info["battery"] is None:
        info["battery"], info["plugged"] = _battery_fallback()
    try:
        du = shutil.disk_usage(Path.home().anchor or "/")
        info["disk_percent"] = round(du.used / du.total * 100, 1)
        info["disk_free_gb"] = round(du.free / 2**30, 1)
    except OSError:
        pass
    return info
