"""Configuration and on-disk locations (~/.jarvis by default)."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any, Dict

DEFAULTS: Dict[str, Any] = {
    "name": "Boss",                      # what Jarvis calls you
    "brain": "auto",                     # auto | ollama | openai | offline
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2",
    "openai_url": "http://127.0.0.1:1234/v1",   # LM Studio, llama.cpp server, vLLM...
    "openai_model": "local-model",
    "openai_key": "",
    "port": 8765,                        # web UI port (always bound to 127.0.0.1)
    "max_steps": 5,                      # tool calls allowed per request
    "confirm_level": "risky",            # risky = ask only for risky actions, all = ask for everything
    "file_roots": [],                    # folders Jarvis may touch; empty = your home folder
    "voice_lang": "en-IN",
    # Background voice assistant ("python -m jarvis_pc listen")
    "reply_style": "tanglish",           # how the voice assistant talks: tanglish | english
    "eleven_lang": "",                   # optional ElevenLabs language_code for Latin-script text, e.g. ta or en
    "voice_tts": "auto",                 # auto = ElevenLabs when it works, else this computer's own voice | elevenlabs | system
    "voice_stt": "offline",              # offline = Vosk only | auto = ElevenLabs Scribe when online | online
    "wake_model": "",                    # folder of the Vosk model; empty = ~/.jarvis/models/vosk-model-small-en-in-0.4
    "mic_device": "",                    # microphone number or part of its name (see: voice --mics); empty = Windows default
    "wake_seconds": 8,                   # after "Hey Jarvis" alone, how long Jarvis waits for the command
    "eleven_key": "",                    # ElevenLabs API key (typed with: python -m jarvis_pc voice --ask-key)
    "eleven_url": "https://api.elevenlabs.io",
    "eleven_voice": "nUX4UWK0Tf1qh5zvFZWR",            # Mini (a library voice; may need a paid ElevenLabs plan)
    "eleven_fallback_voice": "EXAVITQu4vr4xnSDxMaL",   # Sarah (premade; works on the free plan)
    "eleven_model": "eleven_flash_v2_5",
    "eleven_stt_model": "scribe_v2",
    "eleven_monthly_chars": 3000,        # Jarvis stops using ElevenLabs after this many characters a month
    "eleven_max_chars": 200,             # longer replies are shortened before they are spoken
}


def home_dir() -> Path:
    base = os.environ.get("JARVIS_HOME")
    path = Path(base).expanduser() if base else Path.home() / ".jarvis"
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)  # settings, token and personal data: owner only
    except OSError:
        pass
    return path


def write_private(path: Path, text: str) -> None:
    """Write a file that only its owner can read (mode 600), replacing the old one in a single step."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


class Config(dict):
    def __init__(self, data: Dict[str, Any] = None):
        super().__init__(DEFAULTS)
        if data:
            self.update({k: v for k, v in data.items() if k in DEFAULTS})

    @classmethod
    def load(cls) -> "Config":
        path = home_dir() / "config.json"
        data: Dict[str, Any] = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        cfg = cls(data)
        if not path.exists():
            cfg.save()
        return cfg

    def save(self) -> None:
        # config.json may hold an API key, so it is written owner-only
        write_private(home_dir() / "config.json", json.dumps(dict(self), indent=2, ensure_ascii=False))


def get_token() -> str:
    """Secret that the web UI must send. Created once, kept in ~/.jarvis/token."""
    path = home_dir() / "token"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if len(token) >= 16:
            return token
    token = secrets.token_urlsafe(24)
    write_private(path, token)
    return token
