"""Start the background assistant when you sign in to Windows (opt-in, one file, easy to remove).

It writes a single small script into your own Startup folder. Nothing is installed system-wide and no
administrator rights are needed. macOS and Linux are not covered yet: there you start it yourself.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

NAME = "Jarvis Voice.vbs"


def startup_dir() -> Optional[Path]:
    appdata = os.environ.get("APPDATA")
    if sys.platform != "win32" or not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _vbs_quote(value: str) -> str:
    return '"' + str(value).replace('"', '""') + '"'


def script_text(project: Path, python: str, jarvis_home: Optional[str] = None) -> str:
    """A VBScript that starts `python -m jarvis_pc listen --quiet` with no window."""
    pyw = Path(python)
    if pyw.name.lower() == "python.exe" and (pyw.parent / "pythonw.exe").exists():
        pyw = pyw.parent / "pythonw.exe"
    lines = ['Set sh = CreateObject("WScript.Shell")',
             f"sh.CurrentDirectory = {_vbs_quote(project)}"]
    if jarvis_home:
        lines.append(f'sh.Environment("Process")("JARVIS_HOME") = {_vbs_quote(jarvis_home)}')
    lines.append(f'sh.Run {_vbs_quote(_vbs_quote(pyw) + " -m jarvis_pc listen --quiet")}, 0, False')
    return "\r\n".join(lines) + "\r\n"


def project_dir() -> Path:
    return Path(__file__).resolve().parents[2]


def target(folder: Optional[Path] = None) -> Optional[Path]:
    folder = folder or startup_dir()
    return (folder / NAME) if folder else None


def status(folder: Optional[Path] = None) -> bool:
    path = target(folder)
    return bool(path and path.exists())


def enable(folder: Optional[Path] = None, python: Optional[str] = None, project: Optional[Path] = None) -> Path:
    path = target(folder)
    if path is None:
        raise RuntimeError("Autostart is only set up for Windows. On macOS/Linux, run `python -m jarvis_pc listen` yourself.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(script_text(project or project_dir(), python or sys.executable, os.environ.get("JARVIS_HOME")),
                    encoding="utf-8-sig")   # Windows Script Host needs the BOM for non-English paths
    return path


def disable(folder: Optional[Path] = None) -> bool:
    path = target(folder)
    if path and path.exists():
        path.unlink()
        return True
    return False
