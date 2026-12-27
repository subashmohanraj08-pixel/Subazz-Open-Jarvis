import contextlib
import io
import json
import unittest
from unittest import mock

from jarvis_pc import cli
from jarvis_pc.config import Config, home_dir

from .common import Base


def run_cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(list(argv))
    return code, out.getvalue()


def saved():
    return json.loads((home_dir() / "config.json").read_text(encoding="utf-8"))


class ApplyBrainSettings(unittest.TestCase):
    def test_choose_ollama_and_model(self):
        cfg = Config()
        changed, error = cli.apply_brain_settings(cfg, "ollama", "llama3.2:1b")
        self.assertEqual(error, "")
        self.assertEqual(cfg["brain"], "ollama")
        self.assertEqual(cfg["ollama_model"], "llama3.2:1b")
        self.assertEqual(len(changed), 2)

    def test_openai_url_model_and_key(self):
        cfg = Config()
        changed, error = cli.apply_brain_settings(cfg, "openai", "some-model", "https://api.example.com/v1/", "sk-test")
        self.assertEqual(error, "")
        self.assertEqual(cfg["openai_url"], "https://api.example.com/v1")
        self.assertEqual(cfg["openai_model"], "some-model")
        self.assertEqual(cfg["openai_key"], "sk-test")
        self.assertNotIn("sk-test", " ".join(changed))  # the key is never echoed back

    def test_model_without_a_brain_is_refused(self):
        cfg = Config()
        changed, error = cli.apply_brain_settings(cfg, None, "llama3.2")
        self.assertEqual(changed, [])
        self.assertIn("--use", error)
        self.assertEqual(cfg["ollama_model"], Config()["ollama_model"])

    def test_key_only_for_openai(self):
        cfg = Config()
        changed, error = cli.apply_brain_settings(cfg, "ollama", None, None, "sk-test")
        self.assertEqual(changed, [])
        self.assertTrue(error)
        self.assertEqual(cfg["openai_key"], "")

    def test_nothing_to_change(self):
        cfg = Config()
        self.assertEqual(cli.apply_brain_settings(cfg), ([], ""))


class BrainCommand(Base):
    def test_status_with_no_models_explains_the_free_way(self):
        with mock.patch.object(cli.OllamaBrain, "models", side_effect=OSError("down")), \
                mock.patch.object(cli.OllamaBrain, "probe", return_value=None), \
                mock.patch.object(cli.OpenAICompatBrain, "probe", return_value=None):
            code, text = run_cli("brain")
        self.assertEqual(code, 0)
        self.assertIn("Offline", text)
        self.assertIn("ollama pull", text)

    def test_set_ollama_saves_the_file(self):
        with mock.patch.object(cli.OllamaBrain, "models", return_value=["llama3.2:1b"]), \
                mock.patch.object(cli.OllamaBrain, "probe", return_value=None):
            code, text = run_cli("brain", "--use", "ollama", "--model", "llama3.2:1b")
        self.assertEqual(code, 0)
        self.assertEqual(saved()["brain"], "ollama")
        self.assertEqual(saved()["ollama_model"], "llama3.2:1b")
        self.assertIn("Restart Jarvis", text)

    def test_online_key_is_prompted_hidden_and_saved_private(self):
        with mock.patch("getpass.getpass", return_value="sk-secret-123"), \
                mock.patch.object(cli.OllamaBrain, "models", side_effect=OSError("down")), \
                mock.patch.object(cli.OpenAICompatBrain, "probe", return_value=None):
            code, text = run_cli("brain", "--use", "openai", "--url", "https://api.example.com/v1",
                                 "--model", "m1", "--ask-key")
        self.assertEqual(code, 0)
        self.assertNotIn("sk-secret-123", text)
        self.assertEqual(saved()["openai_key"], "sk-secret-123")
        self.assertEqual((home_dir() / "config.json").stat().st_mode & 0o077, 0)  # owner only

    def test_bad_combination_returns_error_and_saves_nothing(self):
        with mock.patch.object(cli.OllamaBrain, "models", side_effect=OSError("down")):
            code, text = run_cli("brain", "--model", "x")
        self.assertEqual(code, 1)
        self.assertIn("--use", text)


if __name__ == "__main__":
    unittest.main()


class ListModels(Base):
    def test_lists_names_without_the_models_prefix_and_sends_the_saved_key(self):
        cfg = Config.load()
        cfg.update({"openai_url": "https://example.test/v1", "openai_key": "SECRETKEY"})
        cfg.save()
        seen = {}

        def fake(url, payload=None, headers=None, timeout=0):
            seen.update(url=url, headers=headers)
            return {"data": [{"id": "models/gemini-b"}, {"id": "models/gemini-a"}]}

        out = io.StringIO()
        with mock.patch("jarvis_pc.brain.base.http_json", fake), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["brain", "--list-models"]), 0)
        self.assertEqual(seen["url"], "https://example.test/v1/models")
        self.assertEqual(seen["headers"], {"Authorization": "Bearer SECRETKEY"})
        self.assertEqual(out.getvalue().split(), ["gemini-a", "gemini-b"])
        self.assertNotIn("SECRETKEY", out.getvalue())

    def test_reports_a_failure_without_the_key(self):
        cfg = Config.load()
        cfg.update({"openai_key": "SECRETKEY"})
        cfg.save()
        out = io.StringIO()
        with mock.patch("jarvis_pc.brain.base.http_json", side_effect=OSError("boom SECRETKEY")), contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["brain", "--list-models"]), 1)
        self.assertNotIn("SECRETKEY", out.getvalue())
