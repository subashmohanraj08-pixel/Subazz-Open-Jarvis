"""`listen` (the background assistant) and `voice` (set it up, test it, stop it)."""
from __future__ import annotations

import getpass
import re
import signal
import sys
import threading
import time
from pathlib import Path

from ..config import Config, home_dir
from ..context import Context
from . import autostart, models, runtime
from . import elevenlabs as E
from .speaker import Speaker

TEST_LINE = "Vanakkam! Naan Jarvis. Ennoda voice ippadi dhaan irukkum. Hey Jarvis nu sollunga, naan ready."
GREETING = "Jarvis ready. Hey Jarvis nu sollunga."
_VOICE_ID = re.compile(r"^[A-Za-z0-9]{10,40}$")


def _log_file() -> Path:
    return home_dir() / "voice.log"


def _open_log():
    path = _log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > 512 * 1024:      # keep the log small
        path.write_text("", encoding="utf-8")
    return open(path, "a", encoding="utf-8", buffering=1)


def _row(ok, label, detail="") -> None:
    from ..cli import _row as row
    row(ok, label, detail)


# ---------------------------------------------------------------- listen
def cmd_listen(args) -> int:
    from ..cli import build
    from .listener import Assistant, AudioIn, VoiceSetupError, VoskEngine

    log_out = None
    if getattr(args, "quiet", False) or sys.stdout is None:
        log_out = _open_log()
        sys.stdout = sys.stderr = log_out        # pythonw has no console; everything goes to the log file

    def log(msg: str) -> None:
        print(time.strftime("%Y-%m-%d %H:%M:%S ") + msg, flush=True)

    cfg = Config.load()
    if runtime.running():
        log("Jarvis voice is already running.")
        return 1
    runtime.beat("starting")     # claim the slot first: loading the speech model takes a few seconds
    ctx = Context(cfg)
    try:
        engine = VoskEngine(models.model_dir(cfg))
        audio = AudioIn()
        audio.start()
    except VoiceSetupError as e:
        log(f"Cannot start: {e}")
        runtime.clear()
        return 2
    speaker = Speaker(cfg)
    online = None
    if str(cfg.get("voice_stt", "offline")) in ("auto", "online") and E.api_key(cfg):
        try:
            online = E.Client(cfg).stt
        except ValueError as e:
            log(f"online speech recognition is off: {e}")
    assistant = Assistant(ctx, build(ctx), speaker, online_stt=online, log=log)
    stop = threading.Event()

    def on_signal(signum, frame):
        stop.set()

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), on_signal)
            except (ValueError, OSError):
                pass
    mode = f"stt={cfg.get('voice_stt', 'offline')} tts={cfg.get('voice_tts', 'auto')}"
    log(f"Jarvis voice started ({mode}). Say 'Hey Jarvis'. Press Ctrl+C to stop.")
    runtime.beat(mode)

    def keep_beating():          # its own thread: a long reply or a slow AI model must not look like a crash
        while not stop.wait(5):
            runtime.beat(mode)

    threading.Thread(target=keep_beating, daemon=True).start()
    try:
        if not getattr(args, "quiet", False):
            speaker.say(GREETING if cfg.get("reply_style") == "tanglish" else "Jarvis is ready. Say Hey Jarvis.")
            audio.flush()        # do not hear our own greeting as "Hey Jarvis"
            engine.reset()
        assistant.run(audio, engine, stop)
    finally:
        audio.stop()
        runtime.clear()
        log("Jarvis voice stopped.")
        if log_out:
            log_out.close()
    return 0


# ---------------------------------------------------------------- voice
def _save(cfg: Config, **changes) -> None:
    cfg.update(changes)
    cfg.save()


def _ask_key(cfg: Config) -> bool:
    print("Paste your ElevenLabs API key (nothing will show while you type), then press Enter.")
    print("Get it at elevenlabs.io > Developers > API keys. It is saved only on this computer.")
    try:
        key = getpass.getpass("API key: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        return False
    if not key or re.search(r"\s", key) or len(key) > 200:
        print("That does not look like an API key, so nothing was saved.")
        return False
    _save(cfg, eleven_key=key)
    print("Saved. Next:  py -3 -m jarvis_pc voice --test")
    return True


def _status(cfg: Config) -> None:
    live = runtime.running()
    _row(True if live else None, "Background assistant", f"running ({live.get('mode', '')})" if live else "not running: py -3 -m jarvis_pc listen")
    _row(True if E.api_key(cfg) else None, "ElevenLabs key", "saved" if E.api_key(cfg) else "not saved: py -3 -m jarvis_pc voice --ask-key")
    sp = Speaker(cfg)
    _row(True, "Speaking", f"{cfg.get('voice_tts')}  main voice {str(cfg.get('eleven_voice'))[:8]}…  fallback {str(cfg.get('eleven_fallback_voice'))[:8]}…")
    _row(True, "ElevenLabs characters this month", f"{sp.used_this_month()} of {cfg.get('eleven_monthly_chars')} allowed by Jarvis")
    _row(True, "Replies", str(cfg.get("reply_style")))
    _row(True if models.installed(cfg) else None, "Offline speech model", "installed" if models.installed(cfg) else "missing: py -3 -m jarvis_pc voice --get-model")
    _row(True, "Listening mode", str(cfg.get("voice_stt")))
    where = autostart.startup_dir()
    _row(True if autostart.status() else None, "Start with Windows",
         "on" if autostart.status() else ("off: py -3 -m jarvis_pc voice --autostart on" if where else "only available on Windows"))


def _test(cfg: Config) -> int:
    print("Testing the voice. You should hear Jarvis speak ...\n")
    sp = Speaker(cfg)
    result = sp.say(TEST_LINE)
    for note in result.notes:
        print(f"  note: {note}")
    if result.engine == "none":
        _row(False, "No voice worked", "no ElevenLabs voice and no system voice was found")
        return 1
    if result.engine == "system":
        _row(None, "Spoke with this computer's own voice", "ElevenLabs did not work (see notes above)")
    else:
        _row(True, f"Spoke with ElevenLabs ({result.engine})", f"voice {result.detail}")
    try:
        from .listener import AudioIn
        AudioIn()
        _row(True, "Microphone library", "installed")
    except Exception as e:
        _row(None, "Microphone library", str(e))
    _row(True if models.installed(cfg) else None, "Offline speech model", "installed" if models.installed(cfg) else "missing: voice --get-model")
    return 0


def cmd_voice(args) -> int:
    cfg = Config.load()
    did = False
    if args.ask_key:
        did = True
        if not _ask_key(cfg):
            return 1
        cfg = Config.load()
    changes = {}
    for flag, key in (("voice", "eleven_voice"), ("fallback_voice", "eleven_fallback_voice")):
        value = getattr(args, flag)
        if value is not None:
            if not _VOICE_ID.match(value):
                print(f"'{value}' is not a voice id (it is the long code at the end of the voice link).")
                return 1
            changes[key] = value
    for flag, key in (("tts", "voice_tts"), ("stt", "voice_stt"), ("reply", "reply_style")):
        value = getattr(args, flag)
        if value is not None:
            changes[key] = value
    if args.lang is not None:
        if args.lang and not re.fullmatch(r"[a-z]{2,3}", args.lang):
            print("--lang must be a short code like ta or en (or '' to switch it off).")
            return 1
        changes["eleven_lang"] = args.lang
    if changes:
        did = True
        _save(cfg, **changes)
        print("Saved: " + ", ".join(f"{k}={v}" for k, v in changes.items()))
        cfg = Config.load()
    if args.get_model:
        did = True
        try:
            path = models.download(cfg)
        except Exception as e:
            print(f"Could not download the model ({type(e).__name__}: {e}). Check your internet and try again.")
            return 1
        print(f"Ready: {path}")
    if args.autostart:
        did = True
        try:
            if args.autostart == "on":
                print(f"Jarvis will now start with Windows ({autostart.enable()}).")
            else:
                print("Start with Windows is off." if autostart.disable() else "It was already off.")
        except RuntimeError as e:
            print(e)
            return 1
    if args.stop:
        did = True
        print("Stopped." if runtime.stop() else "Jarvis voice is not running.")
    if args.test:
        return _test(cfg)
    if args.status or not did:
        _status(cfg)
    return 0


def add_parsers(sub) -> None:
    listen = sub.add_parser("listen", help='background voice assistant: say "Hey Jarvis" (no browser tab needed)')
    listen.add_argument("--quiet", action="store_true", help="no console output; write to ~/.jarvis/voice.log")
    listen.set_defaults(fn=cmd_listen)
    v = sub.add_parser("voice", help="set up, test and control the background voice assistant")
    v.add_argument("--ask-key", action="store_true", help="enter your ElevenLabs API key (hidden)")
    v.add_argument("--voice", help="ElevenLabs voice id for the main voice")
    v.add_argument("--fallback-voice", dest="fallback_voice", help="voice id used when the main voice is not allowed")
    v.add_argument("--tts", choices=("auto", "elevenlabs", "system"), help="how Jarvis speaks")
    v.add_argument("--stt", choices=("offline", "auto", "online"), help="how Jarvis listens (offline keeps audio on this PC)")
    v.add_argument("--reply", choices=("tanglish", "english"), help="the language Jarvis speaks in")
    v.add_argument("--lang", help="ElevenLabs language code for Latin-script replies, e.g. ta or en")
    v.add_argument("--get-model", action="store_true", help="download the offline speech model (36 MB)")
    v.add_argument("--test", action="store_true", help="speak a test sentence and check the setup")
    v.add_argument("--status", action="store_true", help="show the current state")
    v.add_argument("--stop", action="store_true", help="stop the running background assistant")
    v.add_argument("--autostart", choices=("on", "off"), help="start with Windows")
    v.set_defaults(fn=cmd_voice)
