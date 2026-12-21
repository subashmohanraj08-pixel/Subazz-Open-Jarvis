"""The "Hey Jarvis" wake phrase logic lives in the web page; these tests run it with Node when Node is installed."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "jarvis_pc" / "web" / "index.html"
NODE = shutil.which("node")


def page_script() -> str:
    html = PAGE.read_text(encoding="utf-8")
    match = re.search(r"<script>(.*?)</script>", html, re.S)
    assert match, "no inline script found"
    return match.group(1)


def wake_source() -> str:
    """The WAKE_RE constant and the parseWake function, copied out of the page."""
    script = page_script()
    start = script.index("const WAKE_RE")
    end = script.index("function beep()")
    return script[start:end]


@unittest.skipUnless(NODE, "Node is not installed")
class WakePhrase(unittest.TestCase):
    def parse(self, phrases):
        code = wake_source() + "\nconst out = " + json.dumps(phrases) + ".map(parseWake);\nconsole.log(JSON.stringify(out));"
        run = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_wake_with_command(self):
        got = self.parse(["Hey Jarvis open chrome", "hey jarvis, volume 40", "OK Jarvis what is the battery",
                          "Jarvis open chrome pannu", "hai jarvis remind me in 10 minutes"])
        self.assertEqual([g["woke"] for g in got], [True] * 5)
        self.assertEqual([g["command"] for g in got], ["open chrome", "volume 40", "what is the battery",
                                                       "open chrome pannu", "remind me in 10 minutes"])

    def test_wake_alone_has_no_command(self):
        for g in self.parse(["Hey Jarvis", "hey jarvis.", " Jarvis ", "ஜார்விஸ்"]):
            self.assertTrue(g["woke"])
            self.assertEqual(g["command"], "")

    def test_tamil_wake_with_command(self):
        g = self.parse(["ஜார்விஸ் குரோம் திற"])[0]
        self.assertTrue(g["woke"])
        self.assertEqual(g["command"], "குரோம் திற")

    def test_other_speech_is_ignored(self):
        got = self.parse(["open chrome", "I told jarvis to open chrome", "the service is down", "jarvisx open chrome",
                          "", "hey there"])
        self.assertEqual([g["woke"] for g in got], [False] * 6)

    def test_missing_text_is_safe(self):
        code = wake_source() + "\nconsole.log(JSON.stringify([parseWake(null), parseWake(undefined)]));"
        run = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([g["woke"] for g in json.loads(run.stdout)], [False, False])


class PageWiring(unittest.TestCase):
    def test_every_id_the_script_uses_exists(self):
        html = PAGE.read_text(encoding="utf-8")
        script = page_script()
        used = set(re.findall(r"\$\(\"#([\w-]+)\"\)", script))
        present = set(re.findall(r'id="([\w-]+)"', html))
        self.assertEqual(sorted(used - present), [])

    @unittest.skipUnless(NODE, "Node is not installed")
    def test_script_has_valid_syntax(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.js"
            path.write_text(page_script(), encoding="utf-8")
            run = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True, timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_wake_checkbox_and_privacy_hint_present(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertIn('id="wake"', html)
        self.assertIn("send the audio", html)


if __name__ == "__main__":
    unittest.main()
