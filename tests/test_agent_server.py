import http.client
import json
import threading
import time
import unittest
from unittest import mock

from jarvis_pc import platform_ops as P
from jarvis_pc import server as server_mod
from jarvis_pc.agent import Agent
from jarvis_pc.brain import OfflineBrain
from jarvis_pc.brain.base import Brain, Decision

from .common import Base


class Scripted(Brain):
    """A brain that replays a fixed list of decisions."""
    label = "scripted"

    def __init__(self, *decisions):
        self.decisions = list(decisions)

    def decide(self, ctx, history):
        return self.decisions.pop(0) if self.decisions else Decision(say="(script finished)")


def tool(_name, **args):
    return Decision(tool=_name, args=args)


class AgentGate(Base):
    def agent(self, *decisions):
        return Agent(self.ctx, Scripted(*decisions))

    def test_write_needs_approval(self):
        target = self.work / "hello.txt"
        a = self.agent(tool("write_file", path="hello.txt", content="hi"), Decision(say="done"))
        asked = []
        a.run("write it", confirm=lambda n, args, why: asked.append(why) or False)
        self.assertFalse(target.exists())
        self.assertIn("DENIED", a.history[2]["content"])
        self.assertIn("hello.txt", asked[0])

        a = self.agent(tool("write_file", path="hello.txt", content="hi"), Decision(say="done"))
        self.assertEqual(a.run("write it", confirm=lambda *x: True), "done")
        self.assertEqual(target.read_text(), "hi")

    def test_no_confirm_callback_means_no(self):
        a = self.agent(tool("write_file", path="x.txt", content="hi"), Decision(say="ok"))
        a.run("go")
        self.assertFalse((self.work / "x.txt").exists())

    def test_blocked_command_never_reaches_confirm(self):
        a = self.agent(tool("run_command", command="rm -rf /"), Decision(say="ok"))
        called = []
        a.run("go", confirm=lambda *x: called.append(1) or True)
        self.assertEqual(called, [])
        self.assertTrue(a.history[2]["content"].startswith("BLOCKED"))

    def test_sandbox_escape_is_blocked_before_asking(self):
        a = self.agent(tool("write_file", path="../escape.txt", content="x"), Decision(say="ok"))
        called = []
        a.run("go", confirm=lambda *x: called.append(1) or True)
        self.assertEqual(called, [])
        self.assertFalse((self.root / "escape.txt").exists())

    def test_unknown_tool(self):
        a = self.agent(tool("format_everything"), Decision(say="ok"))
        a.run("go")
        self.assertIn("no tool called", a.history[2]["content"])

    def test_confirm_level_all_asks_even_for_open_app(self):
        self.ctx.cfg["confirm_level"] = "all"
        a = self.agent(tool("open_app", name="notepad"), Decision(say="ok"))
        asked = []
        with mock.patch.object(P, "open_app", return_value="opened") as op:
            a.run("go", confirm=lambda *x: asked.append(1) or False)
        self.assertEqual(asked, [1])
        op.assert_not_called()

    def test_readonly_tools_skip_approval_in_all_mode(self):
        self.ctx.cfg["confirm_level"] = "all"
        a = self.agent(tool("time_now"), Decision(say="ok"))
        asked = []
        a.run("go", confirm=lambda *x: asked.append(1) or False)
        self.assertEqual(asked, [])

    def test_trash_is_recoverable_and_move_never_overwrites(self):
        (self.work / "a.txt").write_text("A")
        (self.work / "b.txt").write_text("B")
        a = self.agent(tool("move_file", src="a.txt", dst="b.txt"), tool("trash_file", path="a.txt"), Decision(say="ok"))
        a.run("go", confirm=lambda *x: True)
        self.assertEqual((self.work / "b.txt").read_text(), "B")
        self.assertIn("already exists", a.history[2]["content"])
        self.assertFalse((self.work / "a.txt").exists())
        trashed = list((self.ctx.home / "trash").iterdir())
        self.assertEqual(len(trashed), 1)
        self.assertEqual(trashed[0].read_text(), "A")

    def test_run_command_with_approval(self):
        a = self.agent(tool("run_command", command="echo hello-jarvis"), Decision(say="ok"))
        a.run("go", confirm=lambda *x: True)
        self.assertIn("hello-jarvis", a.history[2]["content"])
        self.assertIn("exit code 0", a.history[2]["content"])

    def test_step_limit(self):
        self.ctx.cfg["max_steps"] = 3
        a = self.agent(*[tool("time_now")] * 10)
        self.assertIn("stopped after several steps", a.run("loop"))

    def test_audit_log_records_decisions(self):
        a = self.agent(tool("write_file", path="x.txt", content="secret-body"), Decision(say="ok"))
        a.run("go", confirm=lambda *x: False)
        kinds = [r["kind"] for r in self.ctx.audit.tail(10)]
        self.assertEqual(kinds, ["user", "denied", "reply"])

    def test_history_is_trimmed(self):
        a = self.agent()
        for i in range(40):
            a.history.append({"role": "user" if i % 2 == 0 else "assistant", "content": str(i)})
        a.run("one more")
        self.assertLessEqual(len(a.history), 26)
        self.assertEqual(a.history[0]["role"], "user")


class ServerTests(Base):
    TOKEN = "t" * 24

    def setUp(self):
        super().setUp()
        self.agent = Agent(self.ctx, OfflineBrain())
        self.srv = server_mod.make_server(self.ctx, self.agent, port=0, token=self.TOKEN)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def call(self, method, path, body=None, token=True, host=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Jarvis-Token"] = self.TOKEN if token is True else token
        if host:
            headers["Host"] = host
        payload = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        try:
            return resp.status, json.loads(data), resp
        except ValueError:
            return resp.status, data, resp

    def wait_job(self, job, until, timeout=6):
        since, events, deadline = 0, [], time.time() + timeout
        while time.time() < deadline:
            _, d, _ = self.call("GET", f"/api/job/{job}?since={since}")
            since = d["next"]
            events += d["events"]
            if until(d, events):
                return d, events
            time.sleep(0.05)
        self.fail(f"job did not reach the expected state; events so far: {events}")

    def test_page_is_served_with_security_headers(self):
        status, body, resp = self.call("GET", "/", token=False)
        self.assertEqual(status, 200)
        self.assertIn(b"Jarvis", body)
        self.assertIn("default-src 'self'", resp.getheader("Content-Security-Policy"))
        self.assertEqual(resp.getheader("X-Frame-Options"), "DENY")

    def test_api_needs_the_token(self):
        self.assertEqual(self.call("GET", "/api/status", token=False)[0], 401)
        self.assertEqual(self.call("GET", "/api/status", token="wrong")[0], 401)
        self.assertEqual(self.call("POST", "/api/chat", {"text": "hi"}, token=False)[0], 401)
        status, body, _ = self.call("GET", "/api/status")
        self.assertEqual(status, 200)
        for key in ("brain", "cpu", "ram", "battery", "alerts"):
            self.assertIn(key, body)

    def test_status_says_whether_the_background_voice_assistant_runs(self):
        from jarvis_pc.voice import runtime
        self.assertFalse(self.call("GET", "/api/status")[1]["voice_background"])
        with mock.patch.object(runtime, "running", return_value={"pid": 1}):
            self.assertTrue(self.call("GET", "/api/status")[1]["voice_background"])

    def test_speak_returns_the_elevenlabs_audio_or_asks_for_the_browser_voice(self):
        from jarvis_pc.voice.speaker import Spoken
        wav = self.root / "x.wav"
        wav.write_bytes(b"RIFFfakewav")
        said = []

        class FakeSpeaker:
            engine = "elevenlabs"

            def __init__(self, cfg, player=None, system=None, **k):
                self.player = player

            def say(self, text):
                said.append(text)
                if FakeSpeaker.engine == "elevenlabs":
                    self.player(wav)
                return Spoken(FakeSpeaker.engine, "v", [])

        with mock.patch.object(server_mod, "Speaker", FakeSpeaker):
            self.ctx.cfg["reply_style"] = "tanglish"
            status, body, resp = self.call("POST", "/api/speak", {"text": "Opened chrome."})
            self.assertEqual(status, 200)
            self.assertEqual(body, b"RIFFfakewav")
            self.assertEqual(resp.getheader("Content-Type"), "audio/wav")
            self.assertEqual(said, ["chrome open pannitten."])          # spoken in Tanglish
            FakeSpeaker.engine = "none"
            self.assertEqual(self.call("POST", "/api/speak", {"text": "hello"})[1], {"fallback": True})
        self.ctx.cfg["voice_tts"] = "system"
        self.assertEqual(self.call("POST", "/api/speak", {"text": "hello"})[1], {"fallback": True})

    def test_speak_needs_the_token(self):
        self.assertEqual(self.call("POST", "/api/speak", {"text": "x"}, token=False)[0], 401)

    def test_page_allows_audio_blobs_only_from_itself(self):
        csp = self.call("GET", "/", token=False)[2].getheader("Content-Security-Policy")
        self.assertIn("media-src 'self' blob:", csp)

    def test_spoken_requests_get_the_short_tanglish_instruction(self):
        from jarvis_pc.brain.base import system_prompt
        seen = []

        class Peek(Brain):
            label = "peek"

            def decide(self, ctx, history):
                seen.append(system_prompt(ctx))
                return Decision(say="ok")

        self.srv.agent = Agent(self.ctx, Peek())
        for spoken in (True, False):
            _, body, _ = self.call("POST", "/api/chat", {"text": "hi", "spoken": spoken})
            self.wait_job(body["job"], lambda d, e: d["done"])
        self.assertIn("Tanglish", seen[0])
        self.assertNotIn("VOICE MODE", seen[1])

    def test_foreign_host_header_is_refused(self):
        self.assertEqual(self.call("GET", "/", token=False, host="evil.example.com")[0], 403)
        self.assertEqual(self.call("GET", "/api/status", host=f"evil.example:{self.port}")[0], 403)
        self.assertEqual(self.call("GET", "/api/status", host=f"localhost:{self.port}")[0], 200)

    def test_chat_round_trip(self):
        status, body, _ = self.call("POST", "/api/chat", {"text": "calculate 6*7"})
        self.assertEqual(status, 200)
        _, events = self.wait_job(body["job"], lambda d, e: d["done"])
        kinds = [e["kind"] for e in events]
        self.assertEqual(kinds, ["tool", "result", "final"])
        self.assertEqual(events[-1]["text"], "6*7 = 42")

    def test_approval_flow_allow(self):
        _, body, _ = self.call("POST", "/api/chat", {"text": "run command: echo from-ui"})
        d, _ = self.wait_job(body["job"], lambda d, e: d["pending"] is not None)
        self.assertEqual(d["pending"]["tool"], "run_command")
        self.assertIn("echo from-ui", d["pending"]["reason"])
        self.assertEqual(self.call("POST", "/api/confirm", {"job": body["job"], "approve": True})[0], 200)
        _, events = self.wait_job(body["job"], lambda d, e: d["done"])
        self.assertIn("from-ui", events[-1]["text"])

    def test_approval_flow_deny(self):
        _, body, _ = self.call("POST", "/api/chat", {"text": "run command: echo nope"})
        self.wait_job(body["job"], lambda d, e: d["pending"] is not None)
        self.call("POST", "/api/confirm", {"job": body["job"], "approve": False})
        _, events = self.wait_job(body["job"], lambda d, e: d["done"])
        self.assertIn("denied", [e["kind"] for e in events])
        self.assertNotIn("nope\n", json.dumps(events))

    def test_second_request_while_busy_is_rejected(self):
        _, body, _ = self.call("POST", "/api/chat", {"text": "run command: echo hold"})
        self.wait_job(body["job"], lambda d, e: d["pending"] is not None)
        self.assertEqual(self.call("POST", "/api/chat", {"text": "what time is it"})[0], 409)
        self.call("POST", "/api/confirm", {"job": body["job"], "approve": False})
        self.wait_job(body["job"], lambda d, e: d["done"])
        self.assertEqual(self.call("POST", "/api/chat", {"text": "what time is it"})[0], 200)

    def test_unanswered_approval_times_out_as_no(self):
        with mock.patch.object(server_mod, "CONFIRM_TIMEOUT", 0.3):
            _, body, _ = self.call("POST", "/api/chat", {"text": "run command: echo late"})
            _, events = self.wait_job(body["job"], lambda d, e: d["done"])
        self.assertIn("denied", [e["kind"] for e in events])

    def test_quick_action_goes_through_the_same_gate(self):
        with mock.patch.object(P, "volume", return_value="Volume up.") as vol:
            _, body, _ = self.call("POST", "/api/action", {"tool": "volume", "args": {"action": "up"}})
            _, events = self.wait_job(body["job"], lambda d, e: d["done"])
        vol.assert_called_once_with("up", None)
        self.assertEqual(events[-1]["text"], "Volume up.")
        _, body, _ = self.call("POST", "/api/action", {"tool": "run_command", "args": {"command": "echo x"}})
        d, _ = self.wait_job(body["job"], lambda d, e: d["pending"] is not None)
        self.call("POST", "/api/confirm", {"job": body["job"], "approve": False})
        self.wait_job(body["job"], lambda d, e: d["done"])

    def test_bad_requests(self):
        self.assertEqual(self.call("POST", "/api/chat", {"text": "  "})[0], 400)
        self.assertEqual(self.call("POST", "/api/chat", raw=b"not json")[0], 400)
        self.assertEqual(self.call("POST", "/api/chat", raw=b"x" * 70000)[0], 400)
        self.assertEqual(self.call("POST", "/api/confirm", {"job": "nope", "approve": True})[0], 409)
        self.assertEqual(self.call("GET", "/api/job/unknown")[0], 404)
        self.assertEqual(self.call("GET", "/nothing")[0], 404)

    def test_timer_alert_reaches_the_ui(self):
        with mock.patch.object(P, "notify"):
            _, body, _ = self.call("POST", "/api/chat", {"text": "timer 1 second"})
            self.wait_job(body["job"], lambda d, e: d["done"])
            time.sleep(1.4)
        _, status, _ = self.call("GET", "/api/status")
        self.assertEqual([a["kind"] for a in status["alerts"]], ["timer"])
        self.assertEqual(self.call("GET", "/api/status")[1]["alerts"], [])


if __name__ == "__main__":
    unittest.main()
