import json
import threading
import unittest
import urllib.request
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from jarvis_pc.config import Config
from jarvis_pc.voice import elevenlabs as E
from jarvis_pc.voice.speaker import Speaker

from .common import Base

PCM = b"\x01\x02" * 400
KEY = "sk_test_SECRET_123"


class Fake(BaseHTTPRequestHandler):
    seen = []
    plan = {}      # voice id -> (status, body)

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        Fake.seen.append({"path": self.path, "key": self.headers.get("xi-api-key"), "body": body})
        if self.path.startswith("/redirect"):
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/steal")
            self.end_headers()
            return
        voice = self.path.split("/v1/text-to-speech/")[-1].split("?")[0] if "/text-to-speech/" in self.path else "stt"
        status, payload = Fake.plan.get(voice, (200, PCM))
        if self.path.startswith("/v1/speech-to-text") and status == 200:
            payload = json.dumps({"text": "hey jarvis open chrome"}).encode()
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode()
        self.send_response(status)
        self.end_headers()
        self.wfile.write(payload)


class WithServer(Base):
    def setUp(self):
        super().setUp()
        Fake.seen, Fake.plan = [], {}
        self.httpd = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.cfg = Config({"eleven_key": KEY, "eleven_url": self.url, "eleven_voice": "MAINVOICE01", "eleven_fallback_voice": "SARAHVOICE01"})

    def kill_server(self):
        self.httpd.shutdown()
        self.httpd.server_close()      # connections are now refused at once instead of timing out

    @staticmethod
    def voice_of(call):
        return call["path"].split("/")[3].split("?")[0]


class ClientTests(WithServer):
    def test_tts_request_shape(self):
        wav = E.Client(self.cfg).tts("Vanakkam Boss", "MAINVOICE01")
        self.assertTrue(wav.startswith(b"RIFF"))
        call = Fake.seen[0]
        self.assertEqual(call["key"], KEY)
        self.assertIn("/v1/text-to-speech/MAINVOICE01?output_format=pcm_24000", call["path"])
        body = json.loads(call["body"])
        self.assertEqual(body["text"], "Vanakkam Boss")
        self.assertEqual(body["model_id"], "eleven_flash_v2_5")
        self.assertNotIn("language_code", body)

    def test_tamil_script_sends_language_code(self):
        E.Client(self.cfg).tts("வணக்கம் நண்பா", "MAINVOICE01")
        self.assertEqual(json.loads(Fake.seen[0]["body"])["language_code"], "ta")

    def test_language_override_for_latin_text(self):
        self.cfg["eleven_lang"] = "ta"
        E.Client(self.cfg).tts("Vanakkam Boss", "MAINVOICE01")
        self.assertEqual(json.loads(Fake.seen[0]["body"])["language_code"], "ta")

    def test_multilingual_model_gets_no_language_code(self):
        self.cfg["eleven_model"] = "eleven_multilingual_v2"
        E.Client(self.cfg).tts("வணக்கம் நண்பா", "MAINVOICE01")
        self.assertNotIn("language_code", json.loads(Fake.seen[0]["body"]))

    def test_error_codes_are_classified_and_never_show_the_key(self):
        for code, payload, kind in [(402, {}, "paid"), (401, {}, "auth"), (429, {}, "quota"),
                                    (400, {"detail": {"status": "paid_plan_required"}}, "paid"),
                                    (400, {"detail": {"status": "quota_exceeded"}}, "quota"), (500, {}, "bad")]:
            Fake.plan["V1"] = (code, payload)
            with self.assertRaises(E.VoiceError) as cm:
                E.Client(self.cfg).tts("hello", "V1")
            self.assertEqual(cm.exception.kind, kind, (code, payload))
            self.assertNotIn(KEY, str(cm.exception))

    def test_empty_audio_is_an_error(self):
        Fake.plan["V1"] = (200, b"\x00")
        with self.assertRaises(E.VoiceError):
            E.Client(self.cfg).tts("hello", "V1")

    def test_no_key_is_an_auth_error(self):
        self.cfg["eleven_key"] = ""
        with mock_env_without_key():
            with self.assertRaises(E.VoiceError) as cm:
                E.Client(self.cfg).tts("hello", "V1")
        self.assertEqual(cm.exception.kind, "auth")

    def test_unreachable_server_is_a_network_error(self):
        self.kill_server()
        with self.assertRaises(E.VoiceError) as cm:
            E.Client(self.cfg).tts("hello", "V1")
        self.assertEqual(cm.exception.kind, "network")

    def test_redirects_are_not_followed(self):
        client = E.Client(self.cfg)
        req = urllib.request.Request(f"{self.url}/redirect", data=b"{}", method="POST", headers={"xi-api-key": KEY})
        with self.assertRaises(E.VoiceError):
            client._call(req)
        self.assertEqual(len(Fake.seen), 1)

    def test_remote_plain_http_is_refused(self):
        for bad in ("http://example.com", "ftp://example.com", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                E.Client(Config({"eleven_url": bad}))
        E.Client(Config({"eleven_url": "https://api.elevenlabs.io"}))

    def test_speech_to_text(self):
        text = E.Client(self.cfg).stt(b"\x00\x01" * 3200)
        self.assertEqual(text, "hey jarvis open chrome")
        call = Fake.seen[0]
        self.assertEqual(call["path"], "/v1/speech-to-text")
        self.assertIn(b'name="model_id"', call["body"])
        self.assertIn(b"scribe_v2", call["body"])
        self.assertIn(b"RIFF", call["body"])


def mock_env_without_key():
    import os
    from unittest import mock
    env = {k: v for k, v in os.environ.items() if k != "ELEVENLABS_API_KEY"}
    return mock.patch.dict(os.environ, env, clear=True)


class SpeakerTests(WithServer):
    def make(self, **cfg):
        self.cfg.update(cfg)
        self.played, self.system_said, self.now = [], [], [1_700_000_000.0]
        return Speaker(self.cfg, player=lambda p: self.played.append(Path(p)) or True,
                       system=lambda t: self.system_said.append(t) or True, clock=lambda: self.now[0])

    def test_main_voice_then_saved_copy_costs_nothing(self):
        sp = self.make()
        first = sp.say("Chrome open pannitten.")
        self.assertEqual((first.engine, first.detail), ("elevenlabs", "MAINVOICE01"))
        again = sp.say("Chrome open pannitten.")
        self.assertEqual(again.engine, "saved")
        self.assertEqual(len(Fake.seen), 1)
        self.assertEqual(sp.used_this_month(), len("Chrome open pannitten."))
        self.assertEqual(len(self.played), 2)

    def test_paid_voice_falls_back_to_the_second_voice_then_is_skipped(self):
        Fake.plan["MAINVOICE01"] = (402, {})
        sp = self.make()
        said = sp.say("Hello Boss")
        self.assertEqual((said.engine, said.detail), ("elevenlabs", "SARAHVOICE01"))
        self.assertTrue(any("paid" in n for n in said.notes))
        Fake.seen.clear()
        sp.say("Another line")
        self.assertEqual([self.voice_of(c) for c in Fake.seen], ["SARAHVOICE01"])   # main voice not tried again
        self.now[0] += 7 * 3600
        Fake.seen.clear()
        sp.say("Third line")
        self.assertEqual(self.voice_of(Fake.seen[0]), "MAINVOICE01")                 # tried again after a while

    def test_both_voices_refused_uses_the_system_voice(self):
        Fake.plan["MAINVOICE01"] = (402, {})
        Fake.plan["SARAHVOICE01"] = (402, {})
        sp = self.make()
        said = sp.say("Hello Boss")
        self.assertEqual(said.engine, "system")
        self.assertEqual(self.system_said, ["Hello Boss"])

    def test_out_of_credits_or_bad_key_skips_all_elevenlabs_for_a_while(self):
        Fake.plan["MAINVOICE01"] = (401, {})
        sp = self.make()
        self.assertEqual(sp.say("Hello").engine, "system")
        Fake.seen.clear()
        self.assertEqual(sp.say("Hello again").engine, "system")
        self.assertEqual(Fake.seen, [])

    def test_no_internet_uses_the_system_voice(self):
        self.kill_server()
        sp = self.make()
        self.assertEqual(sp.say("Hello").engine, "system")

    def test_no_key_uses_the_system_voice(self):
        sp = self.make(eleven_key="")
        with mock_env_without_key():
            said = sp.say("Hello")
        self.assertEqual(said.engine, "system")
        self.assertEqual(Fake.seen, [])

    def test_monthly_budget_stops_elevenlabs(self):
        sp = self.make(eleven_monthly_chars=20)
        self.assertEqual(sp.say("Twelve chars").engine, "elevenlabs")
        said = sp.say("Another longer line")
        self.assertEqual(said.engine, "system")
        self.assertTrue(any("limit" in n for n in said.notes))
        self.now[0] += 32 * 24 * 3600          # next month: a fresh allowance
        self.assertEqual(sp.say("Twelve chars!").engine, "elevenlabs")

    def test_long_replies_are_shortened_before_they_cost_credits(self):
        sp = self.make(eleven_max_chars=40)
        sp.say("First sentence is here. " + "More words follow. " * 20)
        sent = json.loads(Fake.seen[0]["body"])["text"]
        self.assertLessEqual(len(sent), 40)

    def test_system_only_mode_never_calls_elevenlabs(self):
        sp = self.make(voice_tts="system")
        self.assertEqual(sp.say("Hello").engine, "system")
        self.assertEqual(Fake.seen, [])

    def test_saved_audio_and_usage_files_are_private_and_limited(self):
        import os
        import sys
        sp = self.make()
        for i in range(70):
            sp.say(f"line number {i}")
        files = list((self.root / "jarvis_home" / "tts-cache").glob("*.wav"))
        self.assertLessEqual(len(files), 60)
        if sys.platform != "win32":
            self.assertEqual(os.stat(files[0]).st_mode & 0o777, 0o600)

    def test_key_never_reaches_the_cache_or_usage_files(self):
        sp = self.make()
        sp.say("Hello")
        for path in (self.root / "jarvis_home").rglob("*"):
            if path.is_file():
                self.assertNotIn(KEY.encode(), path.read_bytes(), path)


if __name__ == "__main__":
    unittest.main()


class ReviewFixes(WithServer):
    def make(self, **cfg):
        self.cfg.update(cfg)
        self.played, self.system_said = [], []
        return Speaker(self.cfg, player=lambda p: self.played.append(p) or self.play_ok,
                       system=lambda t: self.system_said.append(t) or True, clock=lambda: 1_700_000_000.0)

    play_ok = True

    def test_unplayable_audio_is_not_bought_twice(self):
        sp = self.make()
        self.play_ok = False
        self.assertEqual(sp.say("Hello Boss").engine, "system")
        self.assertEqual(sp.say("Hello Boss").engine, "system")
        self.assertEqual(sp.say("Hello Boss").engine, "system")
        self.assertEqual(len(Fake.seen), 1)               # one purchase, then the saved file is reused

    def test_saved_audio_plays_even_while_the_voice_is_blocked(self):
        sp = self.make()
        sp.say("Hello Boss")
        Fake.plan["MAINVOICE01"] = (402, {})
        sp._block("MAINVOICE01", "paid")
        Fake.seen.clear()
        self.assertEqual(sp.say("Hello Boss").engine, "saved")
        self.assertEqual(Fake.seen, [])

    def test_broken_usage_file_does_not_crash(self):
        sp = self.make()
        (self.root / "jarvis_home" / "voice-usage.json").write_text("[1, 2]")
        self.assertEqual(sp.used_this_month(), 0)
        (self.root / "jarvis_home" / "voice-usage.json").write_text("{bad")
        self.assertEqual(sp.say("Hello").engine, "elevenlabs")

    def test_a_cut_off_response_is_a_network_error(self):
        import http.client
        client = E.Client(self.cfg)
        with mock.patch.object(client, "_open", side_effect=http.client.IncompleteRead(b"x")):
            with self.assertRaises(E.VoiceError) as cm:
                client.tts("hello", "V1")
        self.assertEqual(cm.exception.kind, "network")
