"""The agent loop: ask the brain what to do, check it against the safety rules, run it, repeat."""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

from . import platform_ops as P
from . import tools
from .brain import Brain
from .safety import BLOCKED, CONFIRM

Confirm = Callable[[str, Dict[str, Any], str], bool]   # (tool, args, reason) -> approved?
Emit = Callable[[Dict[str, Any]], None]

MAX_HISTORY = 24
# Results of these tools are personal: the audit log records that they ran, not what they returned.
PRIVATE_RESULTS = {"whatsapp_search", "whatsapp_chats", "profile_show"}
# The voice assistant speaks into a room where anyone may be listening, so these never run by voice.
VOICE_BLOCKED = PRIVATE_RESULTS | {"whatsapp_import", "read_file", "recall", "list_notes", "list_dir", "find_files"}
# A stray or hostile voice must not be able to plant text that later reaches the AI prompt, change the
# clipboard or open arbitrary files. These need the Jarvis screen, where a person can click Allow.
VOICE_NEEDS_SCREEN = {"remember", "forget", "set_profile", "add_routine", "add_folder", "add_contact",
                      "clipboard_write", "open_path"}


def _voice_gate(name: str, args: Dict[str, Any]) -> bool:
    """True when this request is one that voice may not do on its own."""
    if name in VOICE_NEEDS_SCREEN:
        return True
    if name == "open_app":       # only the named apps in the table, never an arbitrary program name
        return str(args.get("name", "")).strip().lower() not in P._APPS[P._plat()]
    return False


class Agent:
    def __init__(self, ctx, brain: Brain):
        self.ctx = ctx
        self.brain = brain
        self.history: List[dict] = []
        tools.load_all()

    def run(self, text: str, confirm: Optional[Confirm] = None, emit: Optional[Emit] = None) -> str:
        emit = emit or (lambda ev: None)
        self.ctx.audit.log("user", text=text)
        self.history.append({"role": "user", "content": text})
        self._trim()
        last_result = ""
        private = False   # did this request touch personal data? then the reply is not logged either
        for _ in range(int(self.ctx.cfg.get("max_steps", 5))):
            decision = self.brain.decide(self.ctx, self.history)
            if decision.tool:
                private = private or decision.tool in PRIVATE_RESULTS
                self.history.append({"role": "assistant",
                                     "content": json.dumps({"tool": decision.tool, "args": decision.args})})
                last_result = self.run_tool(decision.tool, decision.args, confirm, emit)
                self.history.append({"role": "tool", "tool": decision.tool, "content": last_result})
                continue
            reply = (decision.say or "").strip() or "Done."
            self.history.append({"role": "assistant", "content": json.dumps({"say": reply})})
            self.ctx.audit.log("reply", text="(hidden: private data)" if private else reply)
            return reply
        reply = "I stopped after several steps. Last result: " + last_result
        self.ctx.audit.log("reply", text="(hidden: private data)" if private else reply)
        return reply

    def run_tool(self, name: str, args: Dict[str, Any], confirm: Optional[Confirm] = None,
                 emit: Optional[Emit] = None) -> str:
        """Run one tool through the safety gate. Also used directly by the UI's quick buttons."""
        emit = emit or (lambda ev: None)
        registry = tools.load_all()
        if name not in registry:
            msg = f"ERROR: there is no tool called '{name}'."
            emit({"kind": "error", "text": msg})
            return msg
        args = args if isinstance(args, dict) else {}
        if getattr(self.ctx, "voice_mode", False) and name in VOICE_BLOCKED:
            msg = "BLOCKED: this is not done by voice, because the answer would be spoken aloud. Ask on the Jarvis screen."
            self.ctx.audit.log("blocked", tool=name, args=args, reason="voice mode")
            emit({"kind": "blocked", "name": name, "text": msg})
            return msg
        risk, reason = tools.assess(self.ctx, name, args)
        if risk == BLOCKED:
            msg = f"BLOCKED: {reason}"
            self.ctx.audit.log("blocked", tool=name, args=args, reason=reason)
            emit({"kind": "blocked", "name": name, "text": msg})
            return msg
        needs_ok = risk == CONFIRM or (getattr(self.ctx, "voice_mode", False) and _voice_gate(name, args)) or (self.ctx.cfg.get("confirm_level") == "all" and not registry[name].readonly)
        if needs_ok:
            approved = bool(confirm and confirm(name, args, reason))   # no way to ask means no
            self.ctx.audit.log("approved" if approved else "denied", tool=name, args=args, reason=reason)
            if not approved:
                emit({"kind": "denied", "name": name})
                return "DENIED: the user declined this action."
        emit({"kind": "tool", "name": name, "args": args})
        result = tools.execute(self.ctx, name, args)
        self.ctx.audit.log("tool", tool=name, args=args,
                           result="(hidden: private data)" if name in PRIVATE_RESULTS else result)
        emit({"kind": "result", "name": name, "text": result})
        return result

    def _trim(self) -> None:
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]
            while self.history and self.history[0]["role"] != "user":
                self.history.pop(0)
