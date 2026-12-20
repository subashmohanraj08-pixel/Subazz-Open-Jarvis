import http.client
import json
import os
import threading
import unittest

from jarvis_pc import server as server_mod
from jarvis_pc.agent import Agent
from jarvis_pc.auth import MAX_TRIES, SESSION_SECONDS, Auth, AuthError
from jarvis_pc.brain import OfflineBrain

from .common import Base


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class AuthUnit(Base):
    def setUp(self):
        super().setUp()
        self.clock = FakeClock()
        self.auth = Auth(self.ctx.home, clock=self.clock)

    def test_no_pin_means_no_sign_in(self):
        self.assertFalse(self.auth.is_set())
        self.assertTrue(self.auth.session_ok(""))

    def test_pin_length_rules(self):
        for bad in ("123", "x" * 65, ""):
            with self.assertRaises(AuthError):
                self.auth.set_pin(bad)
        self.auth.set_pin("1234")
        self.assertTrue(self.auth.is_set())

    def test_pin_is_stored_as_a_hash_only(self):
        self.auth.set_pin("correct horse")
        raw = (self.ctx.home / "auth.json").read_text()
        self.assertNotIn("correct horse", raw)
        self.assertEqual(json.loads(raw)["iterations"], 200_000)

    @unittest.skipIf(os.name == "nt", "file modes work differently on Windows")
    def test_auth_file_is_owner_only(self):
        self.auth.set_pin("1234")
        self.assertEqual((self.ctx.home / "auth.json").stat().st_mode & 0o777, 0o600)

    def test_login_right_and_wrong(self):
        self.auth.set_pin("1234")
        sid, msg = self.auth.login("1234")
        self.assertTrue(sid)
        self.assertTrue(self.auth.session_ok(sid))
        self.assertFalse(self.auth.session_ok("made-up"))
        sid, msg = self.auth.login("0000")
        self.assertIsNone(sid)
        self.assertIn("tries left", msg)

    def test_lockout_after_wrong_tries_then_recovers(self):
        self.auth.set_pin("1234")
        for _ in range(MAX_TRIES):
            sid, msg = self.auth.login("nope")
        self.assertIn("Wait 60 seconds", msg)
        self.assertIsNone(self.auth.login("1234")[0])      # even the right PIN is refused while locked
        self.clock.now += 61
        self.assertTrue(self.auth.login("1234")[0])

    def test_lockout_gets_longer_each_time(self):
        self.auth.set_pin("1234")
        for _ in range(MAX_TRIES):
            self.auth.login("nope")
        self.clock.now += 61
        for _ in range(MAX_TRIES):
            _, msg = self.auth.login("nope")
        self.assertIn("Wait 120 seconds", msg)

    def test_session_expires(self):
        self.auth.set_pin("1234")
        sid = self.auth.login("1234")[0]
        self.clock.now += SESSION_SECONDS + 1
        self.assertFalse(self.auth.session_ok(sid))

    def test_changing_the_pin_needs_the_old_one_and_ends_sessions(self):
        self.auth.set_pin("1234")
        sid = self.auth.login("1234")[0]
        with self.assertRaises(AuthError):
            self.auth.set_pin("5678", current="wrong")
        self.auth.set_pin("5678", current="1234")
        self.assertFalse(self.auth.session_ok(sid))
        self.assertTrue(self.auth.login("5678")[0])
        self.assertIsNone(self.auth.login("1234")[0])

    def test_remove_pin(self):
        self.auth.set_pin("1234")
        self.auth.remove_pin()
        self.assertFalse(self.auth.is_set())
        self.assertTrue(self.auth.session_ok(""))


class ServerSignIn(Base):
    TOKEN = "t" * 24

    def setUp(self):
        super().setUp()
        self.srv = server_mod.make_server(self.ctx, Agent(self.ctx, OfflineBrain()), port=0, token=self.TOKEN)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def call(self, method, path, body=None, token=True, session=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Jarvis-Token"] = self.TOKEN
        if session:
            headers["X-Jarvis-Session"] = session
        conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers)
        resp = conn.getresponse()
        data = json.loads(resp.read() or b"{}")
        conn.close()
        return resp.status, data

    def test_without_a_pin_everything_works_as_before(self):
        self.assertEqual(self.call("GET", "/api/status")[0], 200)
        self.assertEqual(self.call("GET", "/api/auth")[1], {"pin_set": False, "unlocked": True})

    def test_creating_a_pin_locks_the_api(self):
        status, body = self.call("POST", "/api/pin", {"pin": "1234"})
        self.assertEqual(status, 200)
        sid = body["session"]
        status, body = self.call("GET", "/api/status")
        self.assertEqual((status, body["code"]), (401, "locked"))
        self.assertEqual(self.call("GET", "/api/status", session=sid)[0], 200)
        self.assertEqual(self.call("GET", "/api/tools", session="forged")[0], 401)
        self.assertEqual(self.call("POST", "/api/chat", {"text": "hi"})[1]["code"], "locked")
        self.assertEqual(self.call("GET", "/api/auth")[1], {"pin_set": True, "unlocked": False})
        self.assertEqual(self.call("GET", "/api/auth", session=sid)[1], {"pin_set": True, "unlocked": True})

    def test_login_logout_and_the_token_is_still_needed(self):
        self.call("POST", "/api/pin", {"pin": "1234"})
        status, body = self.call("POST", "/api/login", {"pin": "1234"}, token=False)
        self.assertEqual((status, body["code"]), (401, "auth"))
        status, body = self.call("POST", "/api/login", {"pin": "nope"})
        self.assertEqual((status, body["code"]), (401, "bad_pin"))
        status, body = self.call("POST", "/api/login", {"pin": "1234"})
        self.assertEqual(status, 200)
        sid = body["session"]
        self.call("POST", "/api/logout", {}, session=sid)
        self.assertEqual(self.call("GET", "/api/status", session=sid)[0], 401)

    def test_too_many_wrong_pins_return_429(self):
        self.call("POST", "/api/pin", {"pin": "1234"})
        codes = [self.call("POST", "/api/login", {"pin": "nope"})[0] for _ in range(MAX_TRIES)]
        self.assertEqual(codes[:-1], [401] * (MAX_TRIES - 1))
        self.assertEqual(codes[-1], 429)
        self.assertEqual(self.call("POST", "/api/login", {"pin": "1234"})[0], 429)

    def test_changing_the_pin_needs_a_session_and_the_current_pin(self):
        sid = self.call("POST", "/api/pin", {"pin": "1234"})[1]["session"]
        self.assertEqual(self.call("POST", "/api/pin", {"pin": "9999", "current": "1234"})[0], 401)   # no session
        self.assertEqual(self.call("POST", "/api/pin", {"pin": "9999", "current": "bad"}, session=sid)[0], 400)
        self.assertEqual(self.call("POST", "/api/pin", {"pin": "9999", "current": "1234"}, session=sid)[0], 200)

    def test_pin_changes_are_logged_without_the_pin(self):
        self.call("POST", "/api/pin", {"pin": "s3cret-pin"})
        log = (self.ctx.home / "audit.jsonl").read_text()
        self.assertIn("PIN created or changed", log)
        self.assertNotIn("s3cret-pin", log)


if __name__ == "__main__":
    unittest.main()
