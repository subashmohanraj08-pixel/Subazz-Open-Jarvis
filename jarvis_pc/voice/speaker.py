"""Speaking out loud: ElevenLabs when it is available, this computer's own voice when it is not.

Order for every reply: saved audio (free) -> main ElevenLabs voice -> fallback ElevenLabs voice -> system voice.
A voice that ElevenLabs refuses (needs a paid plan, out of credits, no internet) is skipped for a while so
Jarvis does not wait on it for every sentence.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, NamedTuple, Optional

from ..config import home_dir, write_private
from . import elevenlabs as E

CACHE_FILES = 60
BLOCK_SECONDS = {"paid": 6 * 3600, "bad": 600, "auth": 3600, "quota": 6 * 3600, "network": 30}


class Spoken(NamedTuple):
    engine: str     # elevenlabs | saved | system | none
    detail: str     # which voice
    notes: List[str]   # why something earlier in the chain was skipped


_URL = re.compile(r"https?://\S+")
_MARKUP = re.compile(r"[`*_#>|~]+")


def clean_for_speech(text: str) -> str:
    text = _URL.sub("a link", str(text or ""))
    text = _MARKUP.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def shorten(text: str, limit: int) -> str:
    """Cut at the end of a sentence (or a word) so a long reply does not use up the monthly credits."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    ends = [cut.rfind(c) for c in ".!?।"]
    best = max(ends)
    if best >= limit // 3:
        return cut[:best + 1]
    return cut[:cut.rfind(" ")] if " " in cut else cut


def play_wav(path: Path) -> bool:
    """Play a WAV file and wait for it to finish."""
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME)
            return True
        if sys.platform == "darwin":
            return subprocess.run(["afplay", str(path)], timeout=120).returncode == 0
        for cmd in (["paplay"], ["aplay", "-q"], ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]):
            if shutil.which(cmd[0]):
                return subprocess.run(cmd + [str(path)], timeout=120).returncode == 0
    except Exception:
        pass
    return False


def system_say(text: str) -> bool:
    """This computer's own voice. The text goes in through stdin or after '--', never through a shell."""
    try:
        if sys.platform == "win32":
            script = ("[Console]::InputEncoding = [Text.Encoding]::UTF8; Add-Type -AssemblyName System.Speech; "
                      "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                      "try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female) } catch {}; "
                      "$s.Speak([Console]::In.ReadToEnd())")
            run = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                 input=text.encode("utf-8"), capture_output=True, timeout=120,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return run.returncode == 0
        if sys.platform == "darwin":
            return subprocess.run(["say", "-v", "Samantha"], input=text.encode("utf-8"), timeout=120).returncode == 0
        for exe in ("espeak-ng", "espeak"):
            if shutil.which(exe):
                return subprocess.run([exe, "--stdin"], input=text.encode("utf-8"), timeout=120).returncode == 0
        if shutil.which("spd-say"):
            return subprocess.run(["spd-say", "-w", "--", text], timeout=120).returncode == 0
    except Exception:
        pass
    return False


def beep() -> None:
    try:
        if sys.platform == "win32":
            import winsound
            winsound.Beep(880, 120)
        else:
            sys.stdout.write("\a")
            sys.stdout.flush()
    except Exception:
        pass


class Speaker:
    def __init__(self, cfg, *, player: Callable[[Path], bool] = play_wav,
                 system: Callable[[str], bool] = system_say, clock: Callable[[], float] = time.time,
                 home: Optional[Path] = None):
        self.cfg = cfg
        self._play, self._system, self._clock = player, system, clock
        self.home = Path(home) if home else home_dir()
        self.cache = self.home / "tts-cache"
        self._blocked: Dict[str, float] = {}      # voice id (or "*") -> time until which it is skipped
        self._client: Optional[E.Client] = None

    # ----- credit budget (counted in characters, per calendar month) -----
    def _usage_file(self) -> Path:
        return self.home / "voice-usage.json"

    def used_this_month(self) -> int:
        month = datetime.fromtimestamp(self._clock()).strftime("%Y-%m")
        try:
            data = json.loads(self._usage_file().read_text(encoding="utf-8"))
            return int(data.get("chars", 0)) if data.get("month") == month else 0
        except (OSError, ValueError, AttributeError, TypeError):
            return 0

    def _add_usage(self, chars: int) -> None:
        month = datetime.fromtimestamp(self._clock()).strftime("%Y-%m")
        try:
            write_private(self._usage_file(), json.dumps({"month": month, "chars": self.used_this_month() + chars}))
        except OSError:
            pass

    def budget_left(self) -> int:
        return max(0, int(self.cfg.get("eleven_monthly_chars", 3000)) - self.used_this_month())

    # ----- saved audio -----
    def _cache_path(self, voice: str, text: str) -> Path:
        digest = hashlib.sha256("\x00".join([voice, str(self.cfg.get("eleven_model")), text]).encode("utf-8")).hexdigest()
        return self.cache / f"{digest}.wav"

    def _save(self, path: Path, wav: bytes) -> None:
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(wav)
            files = sorted(self.cache.glob("*.wav"), key=lambda p: p.stat().st_mtime)
            for old in files[:-CACHE_FILES]:
                old.unlink()
        except OSError:
            pass

    # ----- the chain -----
    def _blocked_now(self, voice: str) -> bool:
        now = self._clock()
        return self._blocked.get("*", 0) > now or self._blocked.get(voice, 0) > now

    def _block(self, voice: str, kind: str) -> None:
        until = self._clock() + BLOCK_SECONDS.get(kind, 60)
        self._blocked["*" if kind in ("auth", "quota", "network") else voice] = until

    def voices(self) -> List[str]:
        seen: List[str] = []
        for v in (self.cfg.get("eleven_voice"), self.cfg.get("eleven_fallback_voice")):
            if v and v not in seen:
                seen.append(str(v))
        return seen

    def _eleven(self, text: str, notes: List[str]) -> Optional[Spoken]:
        if not E.api_key(self.cfg):
            notes.append("no ElevenLabs key saved")
            return None
        text = shorten(text, int(self.cfg.get("eleven_max_chars", 200)))
        if self._client is None:
            try:
                self._client = E.Client(self.cfg)
            except ValueError as e:
                notes.append(str(e))
                return None
        for voice in self.voices():
            path = self._cache_path(voice, text)
            if path.exists():                      # a saved copy is free, even while the voice is blocked
                path.touch()
                if self._play(path):
                    return Spoken("saved", voice, notes)
                notes.append("could not play the saved audio")
                return None                        # do not pay for the same sentence again
            if self._blocked_now(voice):
                notes.append(f"skipping voice {voice[:6]}… for now")
                continue
            if len(text) > self.budget_left():
                notes.append("the monthly ElevenLabs limit set in Jarvis is used up")
                return None
            try:
                wav = self._client.tts(text, voice)
            except E.VoiceError as e:
                notes.append(f"voice {voice[:6]}…: {e}")
                self._block(voice, e.kind)
                if e.kind in ("auth", "quota", "network"):
                    return None
                continue
            self._add_usage(len(text))
            self._save(path, wav)
            if path.exists() and self._play(path):
                return Spoken("elevenlabs", voice, notes)
            notes.append("could not play the audio")
            return None
        return None

    def say(self, text: str) -> Spoken:
        text = clean_for_speech(text)
        notes: List[str] = []
        if not text:
            return Spoken("none", "", notes)
        if self.cfg.get("voice_tts", "auto") != "system":
            spoken = self._eleven(text, notes)
            if spoken:
                return spoken
        if self._system(shorten(text, 600)):
            return Spoken("system", "this computer's voice", notes)
        notes.append("no system voice found")
        return Spoken("none", "", notes)
