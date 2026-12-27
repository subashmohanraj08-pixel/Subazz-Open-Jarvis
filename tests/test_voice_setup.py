import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from jarvis_pc import cli
from jarvis_pc.config import Config, home_dir
from jarvis_pc.voice import autostart, models, runtime
from jarvis_pc.voice.speaker import Spoken

from .common import Base


def run_cli(*argv, stdin_key=None):
    out = io.StringIO()
    patches = [mock.patch("getpass.getpass", return_value=stdin_key)] if stdin_key is not None else []
    with contextlib.ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        stack.enter_context(contextlib.redirect_stdout(out))
        code = cli.main(list(argv))
    return code, out.getvalue()


def saved():
    return json.loads((home_dir() / "config.json").read_text(encoding="utf-8"))


class Runtime(Base):
    def test_not_running_without_a_heartbeat(self):
        self.assertIsNone(runtime.running())

    def test_fresh_heartbeat_of_a_live_process(self):
        runtime.beat("test")
        self.assertEqual(runtime.running()["pid"], os.getpid())
        runtime.clear()
        self.assertIsNone(runtime.running())

    def test_stale_heartbeat_does_not_count(self):
        runtime.beat("test")
        self.assertIsNone(runtime.running(now=time.time() + 3600))

    def test_dead_process_does_not_count(self):
        runtime.beat("test")
        with mock.patch.object(runtime, "pid_alive", return_value=False):
            self.assertIsNone(runtime.running())

    def test_stop_never_signals_without_a_fresh_heartbeat(self):
        with mock.patch("os.kill") as kill:
            self.assertFalse(runtime.stop())
            kill.assert_not_called()

    def test_stop_signals_the_recorded_process(self):
        runtime.beat("test")
        with mock.patch("os.kill") as kill, mock.patch.object(runtime, "pid_alive", side_effect=[True, True, False, False]):
            self.assertTrue(runtime.stop(wait=2))
            self.assertEqual(kill.call_args[0][0], os.getpid())
        self.assertIsNone(runtime.running())

    def test_heartbeat_file_is_private(self):
        runtime.beat("x")
        if sys.platform != "win32":
            self.assertEqual(os.stat(home_dir() / "voice.json").st_mode & 0o777, 0o600)


class Unpack(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def make(self, entries):
        path = self.dir / "a.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name, data in entries:
                z.writestr(name, data)
        return path

    def test_normal_archive(self):
        target = self.dir / "out"
        models.safe_unpack(self.make([("m/am/final.mdl", b"x"), ("m/conf/a", b"y")]), target)
        self.assertTrue((target / "m" / "am" / "final.mdl").exists())

    def test_path_traversal_is_refused(self):
        target = self.dir / "out"
        for name in ("../evil.txt", "m/../../evil.txt", "/abs/evil.txt"):
            with self.assertRaises(ValueError, msg=name):
                models.safe_unpack(self.make([(name, b"x")]), target)
        self.assertFalse((self.dir / "evil.txt").exists())

    def test_zip_bomb_is_refused(self):
        with mock.patch.object(models, "MAX_UNPACKED", 100):
            with self.assertRaises(ValueError):
                models.safe_unpack(self.make([("a", b"x" * 500)]), self.dir / "out")


class ModelPaths(Base):
    def test_default_and_custom_location(self):
        cfg = Config()
        self.assertEqual(models.model_dir(cfg), home_dir() / "models" / models.NAME)
        self.assertFalse(models.installed(cfg))
        cfg["wake_model"] = str(self.root / "mine")
        (self.root / "mine" / "am").mkdir(parents=True)
        (self.root / "mine" / "am" / "final.mdl").write_text("x")
        self.assertTrue(models.installed(cfg))

    def test_download_url_is_the_official_https_host(self):
        self.assertTrue(models.URL.startswith("https://alphacephei.com/vosk/models/"))


class Autostart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.startup = Path(tmp.name) / "Startup"

    def test_script_runs_listen_hidden_in_the_project_folder(self):
        text = autostart.script_text(Path("C:/Jarvis Folder/subazz"), "C:/Python/python.exe", "D:/data")
        self.assertIn("jarvis_pc listen --quiet", text)
        self.assertIn(", 0, False", text)                       # window style 0: hidden
        self.assertIn('CurrentDirectory = "C:/Jarvis Folder/subazz"', text)
        self.assertIn('Environment("Process")("JARVIS_HOME") = "D:/data"', text)

    def test_quotes_are_escaped(self):
        text = autostart.script_text(Path('C:/a"b'), "py.exe")
        self.assertIn('C:/a""b', text)

    def test_enable_status_disable(self):
        self.assertFalse(autostart.status(self.startup))
        path = autostart.enable(self.startup, python="python.exe", project=Path("/proj"))
        self.assertTrue(path.exists())
        self.assertTrue(autostart.status(self.startup))
        self.assertTrue(autostart.disable(self.startup))
        self.assertFalse(autostart.status(self.startup))
        self.assertFalse(autostart.disable(self.startup))

    @unittest.skipIf(sys.platform == "win32", "checks the non-Windows message")
    def test_not_windows(self):
        with self.assertRaises(RuntimeError):
            autostart.enable()


class VoiceCommand(Base):
    def test_ask_key_saves_privately_and_never_prints_it(self):
        code, out = run_cli("voice", "--ask-key", stdin_key="  sk_live_abc123  ")
        self.assertEqual(code, 0)
        self.assertNotIn("sk_live_abc123", out)
        self.assertEqual(saved()["eleven_key"], "sk_live_abc123")
        if sys.platform != "win32":
            self.assertEqual(os.stat(home_dir() / "config.json").st_mode & 0o777, 0o600)
        _, shown = run_cli("config")
        self.assertNotIn("sk_live_abc123", shown)
        self.assertIn("(saved, hidden)", shown)
        _, status = run_cli("voice", "--status")
        self.assertNotIn("sk_live_abc123", status)

    def test_bad_key_input_is_not_saved(self):
        for bad in ("", "has space inside", "x" * 300):
            code, _ = run_cli("voice", "--ask-key", stdin_key=bad)
            self.assertEqual(code, 1)
        self.assertFalse(Config.load().get("eleven_key"))

    def test_voice_ids_and_options(self):
        code, _ = run_cli("voice", "--voice", "nUX4UWK0Tf1qh5zvFZWR", "--fallback-voice", "EXAVITQu4vr4xnSDxMaL",
                          "--tts", "system", "--stt", "auto", "--reply", "english", "--lang", "ta")
        self.assertEqual(code, 0)
        data = saved()
        self.assertEqual((data["eleven_voice"], data["eleven_fallback_voice"]), ("nUX4UWK0Tf1qh5zvFZWR", "EXAVITQu4vr4xnSDxMaL"))
        self.assertEqual((data["voice_tts"], data["voice_stt"], data["reply_style"], data["eleven_lang"]),
                         ("system", "auto", "english", "ta"))

    def test_junk_voice_id_is_refused(self):
        for bad in ("../../x", "a b", "short", "x" * 50, "id;rm -rf"):
            code, _ = run_cli("voice", "--voice", bad)
            self.assertEqual(code, 1, bad)
        self.assertEqual(Config.load()["eleven_voice"], Config()["eleven_voice"])

    def test_defaults_are_safe(self):
        cfg = Config()
        self.assertEqual(cfg["voice_stt"], "offline")          # audio stays on this PC unless asked
        self.assertEqual(cfg["reply_style"], "tanglish")
        self.assertLessEqual(cfg["eleven_monthly_chars"], 5000)
        self.assertEqual(cfg["eleven_voice"], "nUX4UWK0Tf1qh5zvFZWR")
        self.assertEqual(cfg["eleven_fallback_voice"], "EXAVITQu4vr4xnSDxMaL")

    def test_status_runs_and_stop_when_not_running(self):
        code, out = run_cli("voice", "--status")
        self.assertEqual(code, 0)
        self.assertIn("Background assistant", out)
        code, out = run_cli("voice", "--stop")
        self.assertIn("not running", out)

    def test_test_command_reports_the_system_voice_fallback(self):
        class Fake:
            def __init__(self, cfg):
                pass

            def say(self, text):
                return Spoken("system", "this computer's voice", ["no ElevenLabs key saved"])
        with mock.patch("jarvis_pc.voice.cli.Speaker", Fake):
            code, out = run_cli("voice", "--test")
        self.assertEqual(code, 0)
        self.assertIn("computer's own voice", out)
        self.assertIn("no ElevenLabs key saved", out)

    def test_listen_refuses_to_start_twice(self):
        runtime.beat("x")
        from jarvis_pc.voice import listener
        with mock.patch.object(listener, "VoskEngine"), mock.patch.object(listener, "AudioIn"):
            code, out = run_cli("listen")
        self.assertEqual(code, 1)
        self.assertIn("already running", out)

    def test_listen_explains_a_missing_model(self):
        code, out = run_cli("listen")
        self.assertEqual(code, 2)
        self.assertIn("Cannot start", out)


if __name__ == "__main__":
    unittest.main()


class ReviewFixes(Base):
    def test_stop_keeps_the_heartbeat_if_the_process_did_not_quit(self):
        runtime.beat("x")
        with mock.patch("os.kill"), mock.patch.object(runtime, "pid_alive", return_value=True):
            runtime.stop(wait=0.3)
        self.assertTrue((home_dir() / "voice.json").exists())

    def test_beat_survives_a_locked_file(self):
        with mock.patch.object(runtime, "write_private", side_effect=PermissionError):
            runtime.beat("x")

    def test_download_never_wipes_a_folder_that_is_not_jarvis_own(self):
        mine = self.root / "Documents"
        mine.mkdir()
        (mine / "precious.txt").write_text("keep")
        cfg = Config({"wake_model": str(mine)})
        zpath = self.root / "m.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.writestr(f"{models.NAME}/am/final.mdl", b"x")
        data = zpath.read_bytes()

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(models.urllib.request, "urlopen", return_value=Resp(data)):
            with self.assertRaises(ValueError):
                models.download(cfg, say=lambda m: None)
        self.assertEqual((mine / "precious.txt").read_text(), "keep")

    def test_autostart_file_has_a_byte_order_mark(self):
        folder = self.root / "Startup"
        path = autostart.enable(folder, python="python.exe", project=Path("/p"))
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))


class MicDiagnostics(Base):
    def test_level_measures_loudness(self):
        import array
        from jarvis_pc.voice.cli import level
        self.assertEqual(level(b""), 0)
        self.assertEqual(level(b"\x00\x00" * 100), 0)
        self.assertGreater(level(array.array("h", [8000, -8000] * 100).tobytes()), 50)
        self.assertEqual(level(b"\x01"), 0)                # odd byte count does not crash

    def test_mic_choice_is_saved_and_validated(self):
        from jarvis_pc.voice.cli import mic_device
        self.assertEqual(run_cli("voice", "--mic", "3")[0], 0)
        self.assertEqual(mic_device(Config.load()), 3)
        self.assertEqual(run_cli("voice", "--mic", "../x")[0], 1)
        self.assertEqual(mic_device(Config.load()), 3)
        run_cli("voice", "--mic", "")
        self.assertIsNone(mic_device(Config.load()))

    def test_hear_reports_a_silent_mic_and_a_working_one(self):
        import array
        from jarvis_pc.voice import cli as vc

        def fake(chunks, final):
            class Audio:
                def __init__(self, device=None):
                    self.device = device

                def start(self):
                    pass

                def stop(self):
                    pass

                def read(self, t):
                    return chunks.pop(0) if chunks else None

            class Engine:
                def __init__(self, path):
                    pass

                def feed(self, chunk):
                    return (final, "") if final and chunk else (None, "")
            return Audio, Engine

        loud = array.array("h", [9000, -9000] * 100).tobytes()
        for chunks, final, code, words in (([b"\x00\x00" * 100] * 3, None, 1, "almost no sound"),
                                           ([loud] * 3, None, 1, "no words were recognised"),
                                           ([loud] * 2, "hey jarvis", 0, "can hear you")):
            Audio, Engine = fake(list(chunks), final)
            ticks = iter([0, 0, 0, 0, 0, 0, 1000, 1000, 1000])
            with mock.patch("jarvis_pc.voice.listener.AudioIn", Audio), mock.patch("jarvis_pc.voice.listener.VoskEngine", Engine), \
                    mock.patch.object(vc.time, "time", lambda: next(ticks, 1000)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    got = vc._hear(Config(), seconds=5)
            self.assertEqual(got, code, words)
            self.assertIn(words, out.getvalue())
