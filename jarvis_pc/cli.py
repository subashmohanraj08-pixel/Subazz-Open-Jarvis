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
    if os.name == "nt" and sys.stdout is not None:   # pythonw has no console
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


BRAIN_MODES = ("auto", "ollama", "openai", "offline")


def apply_brain_settings(cfg, use=None, model=None, url=None, key=None):
    """Change the brain settings in cfg. Returns (what changed in words, an error message or "")."""
    changed = []
    mode = use or cfg.get("brain", "auto")
    if (model or url or key) and mode not in ("ollama", "openai"):
        return [], "Say which brain the model belongs to: add  --use ollama  or  --use openai."
    if key and mode != "openai":
        return [], "An API key only applies to --use openai."
    if use and use != cfg.get("brain"):
        cfg["brain"] = use
        changed.append(f"brain = {use}")
    prefix = "ollama" if mode == "ollama" else "openai"
    if model:
        cfg[f"{prefix}_model"] = model
        changed.append(f"{prefix}_model = {model}")
    if url:
        cfg[f"{prefix}_url"] = url.rstrip("/")
        changed.append(f"{prefix}_url = {url.rstrip('/')}")
    if key:
        cfg["openai_key"] = key
        changed.append("openai_key = (saved, hidden)")
    return changed, ""


def _list_models(cfg) -> int:
    """Names of the models the saved online service offers (so you can copy one into --model)."""
    from .brain.base import http_json
    url, key = str(cfg["openai_url"]).rstrip("/"), str(cfg.get("openai_key", ""))
    try:
        data = http_json(url + "/models", headers={"Authorization": f"Bearer {key}"} if key else None, timeout=15)
    except Exception as e:
        print(f"Could not list models from {url} ({type(e).__name__}). Check the address and the key.")
        return 1
    names = sorted(str(m.get("id", "")).replace("models/", "") for m in (data.get("data") or []) if isinstance(m, dict))
    print("\n".join(f"  {n}" for n in names if n) or "No models listed.")
    return 0


def cmd_brain(args) -> int:
    """Show which AI brain Jarvis uses, or switch it."""
    import getpass
    from .context import _is_local_url
    cfg = Config.load()
    key = getpass.getpass("API key (typing is hidden, leave empty to keep the saved one): ") if args.ask_key else None
    changed, error = apply_brain_settings(cfg, args.use, args.model, args.url, key or None)
    if error:
        print(error)
        return 1
    if changed:
        cfg.save()
        print("Saved: " + ", ".join(changed))
        print("Restart Jarvis (close its window and start it again) for this to take effect.\n")
    if getattr(args, "list_models", False):
        return _list_models(cfg)
    brain = choose_brain(cfg)
    print(f"Brain setting:  {cfg['brain']}")
    print(f"Jarvis will use: {brain.label}")
    try:
        names = OllamaBrain.models(cfg["ollama_url"])
    except Exception:
        names = None
    if names is None:
        print("Ollama:          not running")
    else:
        print("Ollama:          " + (", ".join(names) if names else "running, but no model downloaded yet"))
    if "Offline" in brain.label:
        print("\nTo talk to Jarvis in plain words, give it a brain. The free way, on your own computer:")
        print("  1. Install Ollama from https://ollama.com and start it.")
        print("  2. Download a model.")
        print("       Small and light:                 ollama pull llama3.2:1b")
        print("       Better, but needs more memory:   ollama pull llama3.2")
        print("  3. Tell Jarvis:       python -m jarvis_pc brain --use ollama --model llama3.2:1b")
        print("  4. Restart Jarvis.")
        print("Or use an online service:  python -m jarvis_pc brain --use openai --url https://api.openai.com/v1 "
              "--model <model name> --ask-key")
    elif cfg["brain"] == "openai" and not _is_local_url(cfg["openai_url"]):
        print("\nThis brain is online, so contacts and WhatsApp chats stay hidden from it by design.")
    return 0


def cmd_config(args) -> int:
    cfg = Config.load()
    print(f"File: {home_dir() / 'config.json'}")
    shown = {k: ("(saved, hidden)" if k.endswith("_key") and v else v) for k, v in dict(cfg).items()}
    print(json.dumps(shown, indent=2, ensure_ascii=False))   # never print API keys: screenshots get shared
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
    from .voice import autostart, models, runtime
    from .voice.elevenlabs import api_key
    print()
    live = runtime.running()
    _row(True if live else None, 'Background voice ("Hey Jarvis" with no tab)', "running" if live else "not running: py -3 -m jarvis_pc listen")
    _row(True if api_key(cfg) else None, "ElevenLabs voice key", "saved" if api_key(cfg) else "optional: py -3 -m jarvis_pc voice --ask-key (else this PC's own voice speaks)")
    _row(True if models.installed(cfg) else None, "Offline speech model", "installed" if models.installed(cfg) else "needed for listen: py -3 -m jarvis_pc voice --get-model")
    _row(True if autostart.status() else None, "Starts with Windows", "yes" if autostart.status() else "no: py -3 -m jarvis_pc voice --autostart on")
    print()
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
    brain = sub.add_parser("brain", help="show or change the AI brain (free local Ollama, or an online service)")
    brain.add_argument("--use", choices=BRAIN_MODES, help="which brain to use")
    brain.add_argument("--model", help="model name, for example llama3.2:1b")
    brain.add_argument("--url", help="server address, if it is not the default")
    brain.add_argument("--ask-key", action="store_true", help="enter an API key (hidden); only for --use openai")
    brain.add_argument("--list-models", action="store_true", help="list the model names your online service offers")
    brain.set_defaults(fn=cmd_brain)
    sub.add_parser("config", help="show settings").set_defaults(fn=cmd_config)
    sub.add_parser("token", help="print the web UI token").set_defaults(fn=cmd_token)
    pin = sub.add_parser("pin", help="set, change or remove the sign-in PIN")
    pin.add_argument("--remove", action="store_true", help="remove the PIN")
    pin.set_defaults(fn=cmd_pin)
    from .voice.cli import add_parsers as add_voice_parsers
    add_voice_parsers(sub)
    args = parser.parse_args(argv)
    return (args.fn if getattr(args, "fn", None) else cmd_chat)(args)


if __name__ == "__main__":
    raise SystemExit(main())
