"""`listen` (the background assistant) and `voice` (set it up, test it, stop it)."""
from __future__ import annotations

import array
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


def mic_device(cfg):
    """The saved microphone choice as sounddevice wants it: a number, a name, or None for the default."""
    value = str(cfg.get("mic_device", "") or "").strip()
    return None if not value else int(value) if value.isdigit() else value


def level(chunk: bytes) -> int:
    """How loud a block of 16-bit audio is, 0 to 100."""
    samples = array.array("h", chunk[: len(chunk) // 2 * 2])
    if not samples:
        return 0
    rms = (sum(s * s for s in samples) / len(samples)) ** 0.5
    return min(100, int(rms / 80))


def _mics() -> int:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        default = sd.default.device[0]
    except Exception as e:
        print(f"Could not list microphones ({type(e).__name__}). Run: py -3 -m pip install -r requirements-voice.txt")
        return 1
    print("Microphones (number, name):")
    for i, d in enumerate(devices):
        if d.get("max_input_channels", 0) > 0:
            print(f"  {i:>2}  {d['name']}" + ("   <- Windows default" if i == default else ""))
    print("\nPick one:  py -3 -m jarvis_pc voice --mic <number>     (back to default:  --mic \"\")")
    return 0


def _hear(cfg: Config, seconds: int = 25) -> int:
    from .listener import AudioIn, VoiceSetupError, VoskEngine
    try:
        engine = VoskEngine(models.model_dir(cfg))
        audio = AudioIn(mic_device(cfg))
        audio.start()
    except VoiceSetupError as e:
        print(e)
        return 2
    print(f"Listening for {seconds} seconds. Say something, then say: Hey Jarvis, volume 40")
    print("(this shows what Jarvis hears, on this screen only; nothing is saved or sent)\n")
    end, peak, heard_any, last = time.time() + seconds, 0, False, ""
    try:
        while time.time() < end:
            chunk = audio.read(0.5)
            if chunk is None:
                continue
            lvl = level(chunk)
            peak = max(peak, lvl)
            final, partial = engine.feed(chunk)
            if final:
                heard_any = True
                print(f"\r  heard: {final}".ljust(78))
                last = ""
            elif partial and partial != last:
                last = partial
                print(f"\r  ...{partial}".ljust(78), end="", flush=True)
            else:
                print(f"\r  mic level {'#' * (lvl // 4):<25} {lvl:>3}".ljust(78), end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        audio.stop()
    print("\n")
    if peak < 3:
        print("The microphone is giving almost no sound. Check the Windows mic is not muted, raise its volume in")
        print("Settings > System > Sound > Input, or choose another one:  py -3 -m jarvis_pc voice --mics")
        return 1
    if not heard_any:
        print("The microphone works, but no words were recognised. Speak closer and clearly, in English,")
        print("or try another microphone:  py -3 -m jarvis_pc voice --mics")
        return 1
    print("Jarvis can hear you. If \"Hey Jarvis\" was written differently above, tell me exactly how it appeared.")
    return 0


def _row(ok, label, detail="") -> None:
    from ..cli import _row as row
    row(ok, label, detail)


class _Showing:
    """Prints what the offline recogniser heard (only with `listen --show`, on your own screen)."""

    def __init__(self, engine):
        self._e = engine

    def feed(self, chunk):
        final, partial = self._e.feed(chunk)
        if final and final.strip():
            print("  heard: " + final, flush=True)
        return final, partial

    def reset(self):
        self._e.reset()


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
        audio = AudioIn(mic_device(cfg))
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
    if getattr(args, "show", False):
        engine = _Showing(engine)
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
        AudioIn(mic_device(cfg))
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
    if args.mic is not None:
        did = True
        if args.mic and not re.fullmatch(r"\d{1,3}", args.mic):
            print("--mic needs the number from:  py -3 -m jarvis_pc voice --mics")
            return 1
        _save(cfg, mic_device=args.mic)
        print(f"Microphone saved: {args.mic or 'Windows default'}")
        cfg = Config.load()
    if args.mics:
        return _mics()
    if args.hear:
        return _hear(cfg)
    if args.test:
        return _test(cfg)
    if args.status or not did:
        _status(cfg)
    return 0


def add_parsers(sub) -> None:
    listen = sub.add_parser("listen", help='background voice assistant: say "Hey Jarvis" (no browser tab needed)')
    listen.add_argument("--quiet", action="store_true", help="no console output; write to ~/.jarvis/voice.log")
    listen.add_argument("--show", action="store_true", help="print what Jarvis hears (for fixing the microphone)")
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
    v.add_argument("--hear", action="store_true", help="25 second microphone test: shows the loudness and the words heard")
    v.add_argument("--mics", action="store_true", help="list the microphones")
    v.add_argument("--mic", help="choose the microphone by its number (from --mics); empty string = default")
    v.add_argument("--status", action="store_true", help="show the current state")
    v.add_argument("--stop", action="store_true", help="stop the running background assistant")
    v.add_argument("--autostart", choices=("on", "off"), help="start with Windows")
    v.set_defaults(fn=cmd_voice)
