"""A very small ElevenLabs client (standard library only): text to speech and speech to text.

The API key travels only in the request header, only over https (or to this computer), and is never
put in an error message, a log line or a redirect.
"""
from __future__ import annotations

import http.client
import io
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from typing import Optional

from ..context import _is_local_url

TTS_FORMAT = "pcm_24000"     # raw 16-bit mono at 24 kHz: free on every plan, easy to wrap as WAV
TTS_RATE = 24000
STT_RATE = 16000
TIMEOUT = 20
MAX_AUDIO = 10 * 1024 * 1024


class VoiceError(Exception):
    """kind: auth (bad key), paid (voice needs a paid plan), quota (out of credits or rate limited),
    network (cannot reach ElevenLabs), bad (the request or voice was refused)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


def api_key(cfg) -> str:
    return (cfg.get("eleven_key") or os.environ.get("ELEVENLABS_API_KEY") or "").strip()


def detect_language(text: str) -> Optional[str]:
    """Tamil and Hindi text is told apart by its script; everything else is left for the model to work out."""
    tamil = sum(1 for c in text if "\u0b80" <= c <= "\u0bff")
    hindi = sum(1 for c in text if "\u0900" <= c <= "\u097f")
    if tamil > hindi and tamil >= 2:
        return "ta"
    if hindi >= 2:
        return "hi"
    return None


def pcm_to_wav(pcm: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return out.getvalue()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # a redirect could carry the key to another host
        return None


def _status_of(body: bytes) -> str:
    try:
        detail = json.loads(body.decode("utf-8", "replace")).get("detail")
    except ValueError:
        return ""
    if isinstance(detail, dict):
        return str(detail.get("status") or "")
    return ""


def _classify(code: int, body: bytes) -> VoiceError:
    status = _status_of(body)
    if code == 402 or status == "paid_plan_required":
        return VoiceError("paid", "this voice needs a paid ElevenLabs plan")
    if status == "quota_exceeded" or code == 429:
        return VoiceError("quota", "out of ElevenLabs credits, or too many requests at once")
    if code in (401, 403):
        return VoiceError("auth", "ElevenLabs did not accept the API key")
    return VoiceError("bad", f"ElevenLabs refused the request ({code} {status})".strip())


class Client:
    def __init__(self, cfg):
        self.cfg = cfg
        base = str(cfg.get("eleven_url") or "https://api.elevenlabs.io").rstrip("/")
        parts = urllib.parse.urlparse(base)
        if not (parts.scheme == "https" or (parts.scheme == "http" and _is_local_url(base))):
            raise ValueError("eleven_url must start with https:// (http is accepted only for this computer)")
        self.base = base
        handlers = [_NoRedirect()]
        if parts.scheme == "http":
            handlers.append(urllib.request.ProxyHandler({}))     # this computer: never through a proxy
        self._open = urllib.request.build_opener(*handlers).open

    def _call(self, req: urllib.request.Request) -> bytes:
        try:
            with self._open(req, timeout=TIMEOUT) as resp:
                data = resp.read(MAX_AUDIO + 1)
        except urllib.error.HTTPError as e:
            try:
                raise _classify(e.code, e.read(4096)) from None
            finally:
                e.close()
        except (urllib.error.URLError, http.client.HTTPException, OSError, TimeoutError):
            raise VoiceError("network", "cannot reach ElevenLabs") from None
        if len(data) > MAX_AUDIO:
            raise VoiceError("bad", "ElevenLabs sent back too much audio")
        return data

    def tts(self, text: str, voice_id: str) -> bytes:
        """Speak text with a voice. Returns WAV bytes."""
        key = api_key(self.cfg)
        if not key:
            raise VoiceError("auth", "no ElevenLabs API key is saved")
        model = str(self.cfg.get("eleven_model") or "eleven_flash_v2_5")
        body = {"text": text, "model_id": model,
                "voice_settings": {"stability": 0.5, "similarity_boost": 0.8, "use_speaker_boost": True, "speed": 1.0}}
        lang = detect_language(text) or (str(self.cfg.get("eleven_lang") or "").strip().lower()[:5] or None)
        if lang and not model.startswith("eleven_multilingual"):   # that family works the language out itself
            body["language_code"] = lang
        url = (f"{self.base}/v1/text-to-speech/{urllib.parse.quote(voice_id, safe='')}"
               f"?output_format={TTS_FORMAT}")
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST", headers={
            "xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/*"})
        pcm = self._call(req)
        if len(pcm) < 200:
            raise VoiceError("bad", "ElevenLabs sent back no audio")
        return pcm_to_wav(pcm, TTS_RATE)

    def stt(self, pcm16k: bytes) -> str:
        """Turn 16 kHz mono 16-bit audio into text with ElevenLabs Scribe."""
        key = api_key(self.cfg)
        if not key:
            raise VoiceError("auth", "no ElevenLabs API key is saved")
        boundary = "jarvis" + uuid.uuid4().hex
        wav = pcm_to_wav(pcm16k, STT_RATE)
        parts = [
            ("model_id", None, str(self.cfg.get("eleven_stt_model") or "scribe_v2").encode()),
            ("tag_audio_events", None, b"false"),
            ("file", "speech.wav", wav),
        ]
        out = io.BytesIO()
        for name, filename, data in parts:
            out.write(f"--{boundary}\r\n".encode())
            disp = f'Content-Disposition: form-data; name="{name}"'
            if filename:
                disp += f'; filename="{filename}"\r\nContent-Type: audio/wav'
            out.write(disp.encode() + b"\r\n\r\n" + data + b"\r\n")
        out.write(f"--{boundary}--\r\n".encode())
        req = urllib.request.Request(f"{self.base}/v1/speech-to-text", data=out.getvalue(), method="POST", headers={
            "xi-api-key": key, "Content-Type": f"multipart/form-data; boundary={boundary}"})
        try:
            return str(json.loads(self._call(req).decode("utf-8", "replace")).get("text") or "").strip()
        except ValueError:
            raise VoiceError("bad", "ElevenLabs sent back something that is not a transcript") from None
