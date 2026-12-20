"""Command line: chat in the terminal, start the HUD, or check your setup."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import sys

from . import __version__
from . import platform_ops as P
from . import tools
from .agent import Agent
from .brain import OllamaBrain, OpenAICompatBrain, choose_brain
from .config import Config, get_token, home_dir
from .context import Context

DIM, CYAN, AMBER, RED, RESET = "\033[2m", "\033[96m", "\033[93m", "\033[91m", "\033[0m"


def _setup_console() -> None:
    if os.name == "nt":
        os.system("")  # switches on ANSI colours in Windows 10+ terminals
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def _short(args: dict) -> str:
    text = ", ".join(f"{k}={v}" for k, v in args.items())
    return text if len(text) <= 100 else text[:97] + "..."


def cli_confirm(name, args, reason) -> bool:
    print(f"\n{AMBER}Jarvis wants to: {reason}{RESET}")
    print(f"{DIM}  {name}({_short(args)}){RESET}")
    try:
        return input(f"{AMBER}Allow? [y/N] {RESET}").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False


def cli_emit(ev) -> None:
    kind = ev.get("kind")
    if kind == "tool":
        print(f"{DIM}  > {ev['name']}({_short(ev['args'])}){RESET}")
    elif kind == "blocked":
        print(f"{RED}  x {ev['name']} was blocked by the safety rules{RESET}")
    elif kind == "denied":
        print(f"{RED}  x {ev['name']} was declined{RESET}")


def build(ctx: Context) -> Agent:
    return Agent(ctx, choose_brain(ctx.cfg))


def cmd_chat(args) -> int:
    ctx = Context()
    agent = build(ctx)
    print(f"{CYAN}Jarvis {__version__}{RESET}  brain: {agent.brain.label}")
    print(f"{DIM}Type a request. 'exit' to quit. 'help' for examples.{RESET}\n")
    while True:
        try:
            text = input(f"{CYAN}you > {RESET}").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text:
            continue
        if text.lower() in ("exit", "quit", "bye"):
            return 0
        print(f"{CYAN}jarvis >{RESET} {agent.run(text, confirm=cli_confirm, emit=cli_emit)}\n")


def cmd_ask(args) -> int:
    ctx = Context()
    agent = build(ctx)
    reply = agent.run(" ".join(args.text), confirm=cli_confirm, emit=cli_emit)
    print(reply)
    return 0


def cmd_gui(args) -> int:
    from .server import serve
    ctx = Context()
    agent = build(ctx)
    print(f"Brain: {agent.brain.label}")
    serve(ctx, agent, open_browser=not args.no_browser)
    return 0


def cmd_tools(args) -> int:
    for t in tools.load_all().values():
        flag = "asks first" if t.risk == "confirm" else "runs directly"
        print(f"{t.name:16} {flag:14} {t.description}")
    return 0


def cmd_token(args) -> int:
    print(get_token())
    return 0


def cmd_pin(args) -> int:
    import getpass
    from .auth import Auth, AuthError
    auth = Auth(home_dir())
    current = ""
    if auth.is_set():
        current = getpass.getpass("Current PIN: ")
        ok, msg = auth.check(current)
        if not ok:
            print(msg)
            return 1
    if args.remove:
        auth.remove_pin()
        print("PIN removed. Jarvis no longer asks for one.")
        return 0
    new = getpass.getpass("New PIN or password (4 to 64 characters): ")
    if new != getpass.getpass("Repeat it: "):
        print("The two entries did not match.")
        return 1
    try:
        auth.set_pin(new, current)
    except AuthError as e:
        print(e)
        return 1
    print("PIN saved. The web screen will ask for it.")
    return 0


def cmd_config(args) -> int:
    cfg = Config.load()
    print(f"File: {home_dir() / 'config.json'}")
    print(json.dumps(dict(cfg), indent=2, ensure_ascii=False))
    return 0


def _row(ok, label, detail="") -> None:
    mark = f"{CYAN}ok  {RESET}" if ok is True else f"{AMBER}warn{RESET}" if ok is None else f"{RED}fail{RESET}"
    print(f" {mark} {label}{DIM + '  ' + detail + RESET if detail else ''}")


def cmd_doctor(args) -> int:
    cfg = Config.load()
    print(f"Jarvis-PC {__version__} on {P.platform.platform()}\n")
    v = sys.version_info
    _row(v >= (3, 9), f"Python {v.major}.{v.minor}.{v.micro}", "needs 3.9 or newer")
    _row(True if P.psutil else None, "psutil", "installed" if P.psutil else "optional: pip install psutil (live CPU/battery on Windows & macOS)")
    try:
        names = OllamaBrain.models(cfg["ollama_url"])
        _row(True if names else None, "Ollama running", f"models: {', '.join(names)}" if names else
             "no models yet: run  ollama pull llama3.2")
    except Exception:
        _row(None, "Ollama not running", "optional: install from ollama.com for free-form AI")
    _row(True if OpenAICompatBrain.probe(cfg) else None, "OpenAI-compatible server (LM Studio etc.)", cfg["openai_url"])
    brain = choose_brain(cfg)
    print(f"\n Brain Jarvis will use: {brain.label}\n")
    if P.IS_WIN:
        _row(bool(shutil.which("powershell")), "PowerShell", "needed for screenshot, clipboard, notifications")
    elif P.IS_MAC:
        _row(bool(shutil.which("osascript")), "osascript")
    else:
        for exe, why in (("pactl", "volume"), ("playerctl", "media keys"), ("xclip", "clipboard"),
                         ("notify-send", "notifications"), ("scrot", "screenshots")):
            _row(True if shutil.which(exe) else None, exe, why)
    from .auth import Auth
    _row(True if Auth(home_dir()).is_set() else None, "Sign-in PIN",
         "set" if Auth(home_dir()).is_set() else "not set: run  python -m jarvis_pc pin")
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", int(cfg["port"])))
        _row(True, f"Port {cfg['port']} is free for the web UI")
    except OSError:
        _row(None, f"Port {cfg['port']} is busy", "Jarvis will try the next ports")
    finally:
        sock.close()
    roots = ", ".join(str(r) for r in Context(cfg).roots())
    print(f"\n Files Jarvis may touch: {roots}\n Settings and logs:      {home_dir()}")
    return 0


def main(argv=None) -> int:
    _setup_console()
    parser = argparse.ArgumentParser(prog="jarvis-pc", description="Jarvis-PC: an assistant that controls your PC.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("chat", help="chat in this terminal (default)").set_defaults(fn=cmd_chat)
    ask = sub.add_parser("ask", help="run one request and exit")
    ask.add_argument("text", nargs="+")
    ask.set_defaults(fn=cmd_ask)
    gui = sub.add_parser("gui", help="start the web HUD")
    gui.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    gui.set_defaults(fn=cmd_gui)
    sub.add_parser("doctor", help="check your setup").set_defaults(fn=cmd_doctor)
    sub.add_parser("tools", help="list what Jarvis can do").set_defaults(fn=cmd_tools)
    sub.add_parser("config", help="show settings").set_defaults(fn=cmd_config)
    sub.add_parser("token", help="print the web UI token").set_defaults(fn=cmd_token)
    pin = sub.add_parser("pin", help="set, change or remove the sign-in PIN")
    pin.add_argument("--remove", action="store_true", help="remove the PIN")
    pin.set_defaults(fn=cmd_pin)
    args = parser.parse_args(argv)
    return (args.fn if getattr(args, "fn", None) else cmd_chat)(args)


if __name__ == "__main__":
    raise SystemExit(main())
