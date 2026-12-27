"""The background assistant: listen for "Hey Jarvis", run the request, speak the answer.

`Assistant` holds the decisions and has no hardware in it, so it is tested with a fake microphone.
`AudioIn` (microphone) and `VoskEngine` (offline speech recognition) are the real parts and need
`pip install -r requirements-voice.txt`.
"""
from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import elevenlabs as E
from . import tanglish
from .numbers import digits
from .speaker import Speaker, beep
from .wake import parse_wake

RATE = 16000
BLOCK = 4000                 # 0.25 s of audio per read
PRE_ROLL = RATE * 2          # keep the last second before speech starts (bytes)
MAX_UTTERANCE = RATE * 2 * 25

NEEDS_APPROVAL = "That needs your approval, so I did not do it. Please ask me on the Jarvis screen."
PRIVATE = "I do not read private details aloud. Please ask me on the Jarvis screen."
FAILED = "Sorry, something went wrong with that."


class VoiceSetupError(Exception):
    """Something the person has to install or switch on. The message says exactly what."""


class Assistant:
    def __init__(self, ctx, agent, speaker: Speaker, *,
                 online_stt: Optional[Callable[[bytes], str]] = None,
                 clock: Callable[[], float] = time.monotonic,
                 log: Callable[[str], None] = lambda msg: None):
        self.ctx, self.agent, self.speaker = ctx, agent, speaker
        self.online_stt, self._clock, self._log = online_stt, clock, log
        self.armed_until = 0.0
        self._flags: List[str] = []
        ctx.voice_mode = True     # private data is never read aloud and risky actions are never approved by voice

    # ----- what was heard -----
    def on_utterance(self, text: str, audio: bytes = b"") -> Optional[str]:
        """One finished sentence. Returns the command that was run, or None."""
        now = self._clock()
        armed = now < self.armed_until
        heard = parse_wake(text)
        if not armed and not heard.woke:
            return None                      # ordinary talk in the room: ignored, and never sent anywhere
        text, heard = self._better(text, heard, audio)
        if armed:
            command = heard.command if heard.woke else text.strip()
            self.armed_until = 0.0
        else:
            command = heard.command
        if not command:
            if not armed:                    # "Hey Jarvis" on its own: wait for the command
                self.armed_until = now + float(self.ctx.cfg.get("wake_seconds", 8))
                beep()
            return None
        self._execute(command)
        return command

    def _better(self, text, heard, audio):
        """Online mode: ask ElevenLabs Scribe for a more accurate transcript, but never depend on it."""
        if not (self.online_stt and audio):
            return text, heard
        try:
            better = self.online_stt(audio)
        except E.VoiceError as e:
            self._log(f"online speech recognition skipped: {e}")
            return text, heard
        except Exception as e:  # a network or library problem must not stop the assistant
            self._log(f"online speech recognition failed: {type(e).__name__}")
            return text, heard
        if not better:
            return text, heard
        again = parse_wake(better)
        if again.woke or self._clock() < self.armed_until:
            return better, again
        return text, heard

    # ----- doing it -----
    def _confirm(self, tool, args, reason) -> bool:
        self._flags.append("approval")       # nobody can click Allow here, so the answer is always no
        return False

    def _emit(self, ev) -> None:
        if ev.get("kind") == "blocked":
            self._flags.append("private" if "not done by voice" in ev.get("text", "") else "blocked")

    def _execute(self, command: str) -> None:
        self._flags = []
        try:
            reply = self.agent.run(digits(command), confirm=self._confirm, emit=self._emit)
        except Exception as e:
            self._log(f"request failed: {type(e).__name__}")
            reply = FAILED
        if "approval" in self._flags:
            reply = NEEDS_APPROVAL
        elif "private" in self._flags:
            reply = PRIVATE
        spoken = self.speaker.say(self._style(reply))
        self._log(f"spoke with {spoken.engine}" + (f" ({'; '.join(spoken.notes)})" if spoken.notes else ""))

    def _style(self, text: str) -> str:
        return tanglish.localize(text, str(self.ctx.cfg.get("reply_style", "tanglish")))

    def tick(self) -> bool:
        """Timers that finished are spoken even though no screen is open. True if something was spoken."""
        spoke = False
        for ev in self.ctx.drain_events():
            if ev.get("kind") == "timer":
                self.speaker.say(self._style(ev.get("text", "")))
                spoke = True
        return spoke

    # ----- the loop -----
    def run(self, audio, engine, stop: threading.Event, heartbeat: Callable[[], None] = lambda: None) -> None:
        buf = bytearray()
        last_beat = 0.0
        while not stop.is_set():
            try:
                if self._clock() - last_beat > 5:
                    heartbeat()
                    last_beat = self._clock()
                if self.tick():              # Jarvis just talked: do not listen to its own voice
                    audio.flush()
                    engine.reset()
                    buf = bytearray()
                chunk = audio.read(0.5)
                if chunk is None:
                    continue
                buf.extend(chunk)
                final, partial = engine.feed(chunk)
                if final is None:
                    if not partial and len(buf) > PRE_ROLL:
                        del buf[:-PRE_ROLL]      # silence: keep only a short lead-in
                    elif len(buf) > MAX_UTTERANCE:
                        del buf[:-MAX_UTTERANCE]
                    continue
                clip, buf = bytes(buf), bytearray()
                if final.strip():
                    self.on_utterance(final, clip)
                    audio.flush()                # drop what was heard while Jarvis was talking
                    engine.reset()
            except Exception as e:               # one bad moment must not end an always-on assistant
                self._log(f"recovered from {type(e).__name__}")
                buf = bytearray()
                stop.wait(1.0)


class AudioIn:
    """The microphone: 16 kHz, mono, 16-bit, in quarter-second blocks."""

    def __init__(self, device=None):
        try:
            import sounddevice as sd
        except (ImportError, OSError) as e:
            raise VoiceSetupError("The microphone library is missing. Run:  py -3 -m pip install -r requirements-voice.txt") from e
        self._sd = sd
        self._q: "queue.Queue[bytes]" = queue.Queue(maxsize=400)
        self._device = device
        self._stream = None

    def _callback(self, indata, frames, time_info, status) -> None:
        try:
            self._q.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def start(self) -> None:
        try:
            self._stream = self._sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, dtype="int16", channels=1,
                                                   device=self._device, callback=self._callback)
            self._stream.start()
        except Exception as e:
            raise VoiceSetupError("Could not open the microphone. In Windows: Settings > Privacy & security > "
                                  "Microphone, switch on 'Let desktop apps access your microphone'. "
                                  f"({type(e).__name__})") from e

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def read(self, timeout: float) -> Optional[bytes]:
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def flush(self) -> None:
        while True:
            try:
                self._q.get_nowait()
            except queue.Empty:
                return


class VoskEngine:
    """Offline speech recognition. The same model spots "Hey Jarvis" and writes down the command."""

    def __init__(self, model_dir: Path):
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except (ImportError, OSError) as e:
            raise VoiceSetupError("The offline speech library is missing. Run:  py -3 -m pip install -r requirements-voice.txt") from e
        if not (Path(model_dir) / "am" / "final.mdl").exists():
            raise VoiceSetupError("The offline speech model is not downloaded yet. Run:  py -3 -m jarvis_pc voice --get-model")
        SetLogLevel(-1)
        self._recognizer_cls = KaldiRecognizer
        self._model = Model(str(model_dir))
        self._rec = KaldiRecognizer(self._model, RATE)

    def feed(self, chunk: bytes) -> Tuple[Optional[str], str]:
        """Returns (finished sentence or None, words heard so far)."""
        if self._rec.AcceptWaveform(chunk):
            return str(json.loads(self._rec.Result()).get("text", "")), ""
        return None, str(json.loads(self._rec.PartialResult()).get("partial", ""))

    def reset(self) -> None:
        self._rec = self._recognizer_cls(self._model, RATE)
