"""Local web server for the HUD. Binds to 127.0.0.1 only and needs the secret token on every API call."""
from __future__ import annotations

import hmac
import json
import threading
import urllib.parse
import uuid
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional

from . import platform_ops as P
from . import tools
from .agent import Agent
from .auth import Auth, AuthError
from .config import get_token
from .context import Context
from .voice import runtime, tanglish
from .voice.speaker import Speaker

WEB_DIR = Path(__file__).with_name("web")
MAX_BODY = 64 * 1024
CONFIRM_TIMEOUT = 120  # seconds the UI has to answer an approval request, then it counts as "no"


class Job:
    """One request being worked on. The browser polls it for events and approvals."""

    def __init__(self, job_id: str):
        self.id = job_id
        self.events: list = []
        self.done = False
        self.pending: Optional[Dict[str, Any]] = None
        self._answered = threading.Event()
        self._approved = False

    def ask(self, name, args, reason) -> bool:
        self._approved = False
        self._answered.clear()
        self.pending = {"tool": name, "args": args, "reason": reason}
        answered = self._answered.wait(timeout=CONFIRM_TIMEOUT)
        self.pending = None
        return bool(answered and self._approved)

    def answer(self, approved: bool) -> None:
        self._approved = approved
        self._answered.set()


class JarvisServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, addr, ctx: Context, agent: Agent, token: str):
        super().__init__(addr, Handler)
        self.ctx, self.agent, self.token = ctx, agent, token
        self.auth = Auth(ctx.home)
        self.jobs: "OrderedDict[str, Job]" = OrderedDict()
        self.busy = threading.Lock()
        self._speaker: Optional[Speaker] = None
        self._speak_lock = threading.Lock()
        self._grabbed: list = []

    def synth(self, text: str) -> Optional[bytes]:
        """WAV audio of `text` in the ElevenLabs voice for the browser to play, or None to use the browser's voice."""
        cfg = self.ctx.cfg
        if cfg.get("voice_tts", "auto") == "system":
            return None
        with self._speak_lock:
            if self._speaker is None:     # one Speaker, so its saved copies, usage count and blocked voices are shared
                self._speaker = Speaker(cfg, player=lambda p: self._grabbed.append(Path(p)) or True, system=lambda t: False)
            self._grabbed.clear()
            spoken = self._speaker.say(tanglish.localize(text, str(cfg.get("reply_style", "tanglish"))))
            if spoken.engine in ("elevenlabs", "saved") and self._grabbed:
                try:
                    return self._grabbed[-1].read_bytes()
                except OSError:
                    return None
        return None

    def start_job(self, work) -> Optional[Job]:
        if not self.busy.acquire(blocking=False):
            return None
        job = Job(uuid.uuid4().hex[:12])
        self.jobs[job.id] = job
        while len(self.jobs) > 40:
            self.jobs.popitem(last=False)

        def target():
            try:
                work(job)
            except Exception as e:  # never leave the browser waiting forever
                job.events.append({"kind": "error", "text": f"{type(e).__name__}: {e}"})
            finally:
                job.done = True
                self.busy.release()

        threading.Thread(target=target, daemon=True).start()
        return job


class Handler(BaseHTTPRequestHandler):
    server: JarvisServer
    server_version = "JarvisPC"

    def log_message(self, *args):  # keep the console clean
        pass

    # ----- plumbing
    def _send(self, code: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: Any) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        # Stops DNS-rebinding: a hostile web page cannot make your browser talk to us under another name.
        port = self.server.server_address[1]
        return self.headers.get("Host", "").lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _auth_ok(self) -> bool:
        return hmac.compare_digest(self.headers.get("X-Jarvis-Token", ""), self.server.token)

    def _session(self) -> str:
        return self.headers.get("X-Jarvis-Session", "")

    def _need_token(self):
        return self._json(401, {"error": "missing or wrong token", "code": "auth"})

    def _need_session(self):
        return self._json(401, {"error": "locked", "code": "locked"})

    def _body(self) -> Optional[dict]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length > MAX_BODY:
            return None
        try:
            obj = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None
        return obj if isinstance(obj, dict) else None

    # ----- routes
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if not self._host_ok():
            return self._json(403, {"error": "unexpected host name"})
        if path in ("/", "/index.html"):
            csp = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                   "img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            html = (WEB_DIR / "index.html").read_bytes()
            return self._send(200, html, "text/html; charset=utf-8",
                              {"Content-Security-Policy": csp, "X-Frame-Options": "DENY"})
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if not path.startswith("/api/"):
            return self._json(404, {"error": "not found"})
        if not self._auth_ok():
            return self._need_token()
        srv = self.server
        if path == "/api/auth":
            return self._json(200, {"pin_set": srv.auth.is_set(), "unlocked": srv.auth.session_ok(self._session())})
        if not srv.auth.session_ok(self._session()):
            return self._need_session()
        if path == "/api/status":
            info = P.system_info(cpu_interval=None)
            return self._json(200, {
                "name": srv.ctx.cfg.get("name", "Boss"), "brain": getattr(srv.agent.brain, "label", "brain"),
                "cpu": info["cpu"], "ram": info["ram_percent"], "battery": info["battery"],
                "plugged": info["plugged"], "busy": srv.busy.locked(), "alerts": srv.ctx.drain_events(),
                "voice_lang": srv.ctx.cfg.get("voice_lang", "en-IN"),
                "voice_background": bool(runtime.running()),
            })
        if path == "/api/tools":
            return self._json(200, [{"name": t.name, "description": t.description, "params": t.params, "risk": t.risk}
                                    for t in tools.load_all().values()])
        if path.startswith("/api/job/"):
            job = srv.jobs.get(path.rsplit("/", 1)[-1])
            if not job:
                return self._json(404, {"error": "unknown job"})
            try:
                since = max(0, int(urllib.parse.parse_qs(query).get("since", ["0"])[0]))
            except ValueError:
                since = 0
            done = job.done                    # read first: if done, every event is already in the list
            events = job.events[since:]
            return self._json(200, {"events": events, "next": since + len(events), "done": done,
                                    "pending": job.pending})
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.partition("?")[0]
        if not self._host_ok():
            return self._json(403, {"error": "unexpected host name"})
        if not self._auth_ok():
            return self._need_token()
        body = self._body()
        if body is None:
            return self._json(400, {"error": "invalid or oversized JSON body"})
        srv = self.server

        # sign-in routes need only the token; everything below them needs a signed-in session too
        if path == "/api/login":
            sid, msg = srv.auth.login(str(body.get("pin", "")))
            if sid is None:
                return self._json(429 if srv.auth.locked_out() else 401, {"error": msg, "code": "bad_pin"})
            return self._json(200, {"session": sid})
        if not srv.auth.session_ok(self._session()):
            return self._need_session()
        if path == "/api/pin":
            try:
                sid = srv.auth.set_pin(str(body.get("pin", "")), str(body.get("current", "")))
            except AuthError as e:
                return self._json(400, {"error": str(e), "code": "bad_pin"})
            srv.ctx.audit.log("pin", text="PIN created or changed")
            return self._json(200, {"session": sid})
        if path == "/api/logout":
            srv.auth.logout(self._session())
            return self._json(200, {"ok": True})

        if path == "/api/speak":
            wav = srv.synth(str(body.get("text", ""))[:600])
            if wav is None:
                return self._json(200, {"fallback": True})
            return self._send(200, wav, "audio/wav")

        if path == "/api/chat":
            text = str(body.get("text", "")).strip()[:2000]
            if not text:
                return self._json(400, {"error": "empty message"})
            spoken = bool(body.get("spoken"))

            def work(job: Job):
                srv.ctx.spoken_reply = spoken
                reply = srv.agent.run(text, confirm=job.ask, emit=job.events.append)
                job.events.append({"kind": "final", "text": reply})
        elif path == "/api/action":
            name, args = str(body.get("tool", "")), body.get("args") or {}

            def work(job: Job):
                result = srv.agent.run_tool(name, args, confirm=job.ask, emit=job.events.append)
                job.events.append({"kind": "final", "text": result})
        elif path == "/api/confirm":
            job = srv.jobs.get(str(body.get("job", "")))
            if not job or not job.pending:
                return self._json(409, {"error": "nothing is waiting for approval"})
            job.answer(bool(body.get("approve")))
            return self._json(200, {"ok": True})
        else:
            return self._json(404, {"error": "not found"})

        job = srv.start_job(work)
        if job is None:
            return self._json(409, {"error": "Jarvis is still working on the previous request"})
        return self._json(200, {"job": job.id})


def make_server(ctx: Context, agent: Agent, port: Optional[int] = None, token: Optional[str] = None) -> JarvisServer:
    return JarvisServer(("127.0.0.1", ctx.cfg["port"] if port is None else port), ctx, agent, token or get_token())


def serve(ctx: Context, agent: Agent, open_browser: bool = True) -> None:
    base = int(ctx.cfg["port"])
    srv = None
    for port in range(base, base + 11):
        try:
            srv = make_server(ctx, agent, port)
            break
        except OSError:
            continue
    if srv is None:
        raise SystemExit(f"Ports {base}-{base + 10} are all busy. Close the other Jarvis or change 'port' in config.")
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={srv.token}"
    print(f"Jarvis is ready: {url}")
    print("Keep this window open. Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nJarvis stopped.")
    finally:
        srv.server_close()
