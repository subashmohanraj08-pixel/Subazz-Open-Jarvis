"""A rule-based brain that needs no AI model. Understands English and common Tanglish commands.

It is what makes Jarvis useful the moment it is installed, and what it falls back to if the model is down.
"""
from __future__ import annotations

import re
from typing import Callable, List, Optional

from .base import Brain, Decision

HELP = (
    "I'm running without an AI model, so I understand direct commands. Try:\n"
    "  open chrome | close spotify | volume 40 | volume up | mute | next song | lock | screenshot\n"
    "  battery | what time is it | search for python tutorials | youtube lofi music\n"
    "  list files in downloads | find file report | remember my wifi is HomeNet | note: buy milk\n"
    "  timer 10 minutes | remind me in 5 minutes to stretch | calculate 12*(3+4) | shutdown\n"
    "  my name is Subash | my github is <username> | github repos | add routine 07:00 gym | show profile\n"
    "  import whatsapp <exported file> | search whatsapp for dinner | latest whatsapp from Amma\n"
    "For free-form conversation, install Ollama (ollama.com), run `ollama pull llama3.2`, and restart me."
)

_PREFIX = re.compile(r"^\s*(?:(?:hey|hi|ok|okay)\s+)?jarvis\s*[,:!\-]*\s*", re.I)
_LEAD = re.compile(r"^\s*(?:please|pls|plz|can you|could you|will you|would you|kindly)\s+", re.I)
_TAIL = re.compile(r"\s+(?:pannu|pannunga|panni|pannidu|pannuga|podu|poduga|pls|plz|please|da|ma|sir|boss|for me)\s*[.!?]*$", re.I)
_UNIT = r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)"


def _d(tool: str, **args) -> Decision:
    return Decision(tool=tool, args=args)


def _say(text: str) -> Decision:
    return Decision(say=text)


def normalize(text: str) -> str:
    t = _PREFIX.sub("", text.strip())
    for _ in range(3):
        t = _LEAD.sub("", t)
    for _ in range(3):
        t = _TAIL.sub("", t)
    return t.strip().rstrip(".!? ").strip()


def _secs(n: str, unit: str) -> int:
    mult = 3600 if unit.lower().startswith("h") else 60 if unit.lower().startswith("m") else 1
    return int(float(n) * mult)


Rule = Callable[[str, object], Optional[Decision]]


def r_power(t, ctx):
    if re.fullmatch(r"(?:cancel|abort|stop)\s+(?:the\s+)?(?:shut\s*down|restart|reboot)", t, re.I):
        return _d("power", action="cancel")
    if re.fullmatch(r"(?:shut\s*down|power\s*off|turn\s*off)(?:\s+(?:the\s+|my\s+)?(?:pc|computer|laptop|system))?", t, re.I):
        return _d("power", action="shutdown")
    if re.fullmatch(r"(?:restart|reboot)(?:\s+(?:the\s+|my\s+)?(?:pc|computer|laptop|system))?", t, re.I):
        return _d("power", action="restart")
    if re.fullmatch(r"(?:sleep|hibernate|put\s+(?:the\s+|my\s+)?(?:pc|computer|laptop)\s+to\s+sleep)", t, re.I):
        return _d("power", action="sleep")
    if re.fullmatch(r"(?:log\s*out|sign\s*out)", t, re.I):
        return _d("power", action="logout")


def r_command(t, ctx):
    m = re.match(r"^(?:run|execute)\s+(?:the\s+)?(?:command|cmd)\s*[:\-]?\s*(.+)$", t, re.I) or \
        re.match(r"^(?:cmd|shell|terminal)\s*[:>\-]\s*(.+)$", t, re.I)
    if m:
        return _d("run_command", command=m.group(1).strip())


def r_volume(t, ctx):
    m = re.fullmatch(r"(?:set\s+)?(?:the\s+)?(?:volume|sound)\s*(?:to|at)?\s*(\d{1,3})\s*%?", t, re.I)
    if m:
        return _d("volume", action="set", level=min(100, int(m.group(1))))
    if re.fullmatch(r"unmute(?:\s+(?:the\s+)?(?:sound|volume|pc|computer))?", t, re.I):
        return _d("volume", action="unmute")
    if re.fullmatch(r"mute(?:\s+(?:the\s+)?(?:sound|volume|pc|computer))?", t, re.I):
        return _d("volume", action="mute")
    if re.search(r"\b(?:louder|turn\s+it\s+up)\b", t, re.I) or \
            re.search(r"\b(?:volume|sound)\b.*\b(?:up|increase|raise|more|high|adhigam|athigam)\b", t, re.I) or \
            re.search(r"\b(?:increase|raise|turn\s+up)\b.*\b(?:volume|sound)\b", t, re.I):
        return _d("volume", action="up")
    if re.search(r"\b(?:quieter|turn\s+it\s+down)\b", t, re.I) or \
            re.search(r"\b(?:volume|sound)\b.*\b(?:down|decrease|lower|reduce|less|low|kammi|kuraiyu)\b", t, re.I) or \
            re.search(r"\b(?:decrease|lower|reduce|turn\s+down)\b.*\b(?:volume|sound)\b", t, re.I):
        return _d("volume", action="down")


def r_brightness(t, ctx):
    m = re.search(r"\bbrightness\b\D{0,10}(\d{1,3})", t, re.I)
    if m:
        return _d("brightness", level=min(100, int(m.group(1))))


def r_media(t, ctx):
    if re.fullmatch(r"(?:play|pause|resume|stop)(?:\s+(?:the\s+)?(?:music|song|video|media|track))?", t, re.I):
        return _d("media", action="stop" if t.lower().startswith("stop") else "play_pause")
    if re.fullmatch(r"(?:next|skip)(?:\s+(?:the\s+)?(?:song|track|video))?", t, re.I):
        return _d("media", action="next")
    if re.fullmatch(r"(?:previous|prev|back)(?:\s+(?:the\s+)?(?:song|track|video))?", t, re.I):
        return _d("media", action="previous")


def r_screen(t, ctx):
    if re.match(r"^lock\b", t, re.I):
        return _d("lock_screen")
    if re.search(r"screen\s*shot|capture\s+(?:the\s+)?screen", t, re.I):
        return _d("screenshot")


def r_clipboard(t, ctx):
    if re.fullmatch(r"(?:read|show|what(?:'s| is)(?:\s+in)?)\s*(?:my\s+|the\s+)?clipboard", t, re.I):
        return _d("clipboard_read")
    m = re.fullmatch(r"copy\s+(.+?)\s+to\s+(?:the\s+)?clipboard", t, re.I)
    if m:
        return _d("clipboard_write", text=m.group(1))


def r_info(t, ctx):
    if re.search(r"\b(?:battery|cpu|ram|memory usage|disk space|storage|system\s+(?:status|info)|pc\s+(?:status|info))\b", t, re.I):
        return _d("system_info")


def r_time(t, ctx):
    if re.search(r"\b(?:what(?:'s| is)?\s+(?:the\s+)?(?:time|date|day)|current\s+(?:time|date)|time\s+now|today'?s\s+date|time\s+enna|date\s+enna)\b", t, re.I) \
            or re.fullmatch(r"(?:time|date)", t, re.I):
        return _d("time_now")


def r_timer(t, ctx):
    if re.match(r"^remind\s+me\b", t, re.I):
        m = re.search(r"\b(?:in|after)\s+(\d+(?:\.\d+)?)\s*" + _UNIT + r"\b\s*(?:to|that|about)?\s*(.*)$", t, re.I)
        if m:
            return _d("set_timer", seconds=_secs(m.group(1), m.group(2)), label=m.group(3).strip() or "Reminder")
    m = re.match(r"^cancel\s+timer\s+#?(\d+)$", t, re.I)
    if m:
        return _d("cancel_timer", id=int(m.group(1)))
    if re.fullmatch(r"(?:list|show)?\s*timers", t, re.I):
        return _d("list_timers")
    if re.search(r"\btimer\b", t, re.I):
        m = re.search(r"(\d+(?:\.\d+)?)\s*" + _UNIT + r"\b", t, re.I)
        if m:
            return _d("set_timer", seconds=_secs(m.group(1), m.group(2)), label="Timer")


def r_calc(t, ctx):
    m = re.fullmatch(r"(?:calculate|calc|compute|evaluate|what(?:'s| is)|whats)?\s*([\d\s+\-*/().%^x×÷]+?)\s*=?\s*\??", t, re.I)
    if not m:
        return None
    expr = re.sub(r"(?<=\d)\s*[x×]\s*(?=\d)", "*", m.group(1)).replace("÷", "/").strip()
    if re.search(r"\d", expr) and re.search(r"[+\-*/%^]", expr[1:]):
        return _d("calculate", expression=expr)


def r_memory(t, ctx):
    m = re.match(r"^remember\s+(?:that\s+)?(?:my\s+)?(.+?)\s+(?:is|are|=|:)\s+(.+)$", t, re.I)
    if m:
        return _d("remember", key=m.group(1), value=m.group(2))
    m = re.match(r"^forget\s+(?:my\s+)?(.+)$", t, re.I)
    if m:
        return _d("forget", key=m.group(1))
    m = re.match(r"^(?:what(?:'s| is)|whats|recall|tell me)\s+my\s+(.+)$", t, re.I)
    if m:
        return _d("recall", key=m.group(1))
    if re.fullmatch(r"(?:what do you remember|recall everything|what do you know about me)", t, re.I):
        return _d("recall", key="")
    m = re.match(r"^(?:take a note|add a note|add note|note)\s*[:\-]?\s*(.+)$", t, re.I)
    if m:
        return _d("add_note", text=m.group(1))
    if re.fullmatch(r"(?:show|list|read)\s+(?:my\s+)?notes", t, re.I):
        return _d("list_notes")


def r_search(t, ctx):
    m = re.match(r"^(?:play|search)\s+(.+?)\s+(?:on|in)\s+youtube$", t, re.I) or re.match(r"^youtube\s+(.+)$", t, re.I)
    if m:
        return _d("web_search", query=m.group(1), engine="youtube")
    m = re.match(r"^(?:google|search(?:\s+for)?|search\s+the\s+web\s+for|look\s*up)\s+(.+?)(?:\s+on\s+google)?$", t, re.I) or \
        re.match(r"^(.+?)\s+(?:search|google)$", t, re.I)
    if m:
        return _d("web_search", query=m.group(1), engine="google")


_URL = r"((?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?)"


def r_url(t, ctx):
    m = re.fullmatch(r"(?:open|go\s+to|visit|browse)\s+" + _URL, t, re.I) or re.fullmatch(_URL + r"\s+(?:open|thira)", t, re.I)
    if m:
        return _d("open_url", url=m.group(1))


def r_files(t, ctx):
    m = re.fullmatch(r"(?:open|show)\s+(?:my\s+)?(downloads|desktop|documents|pictures|music|videos|home)(?:\s+folder)?", t, re.I)
    if m:
        return _d("open_path", path="~" if m.group(1).lower() == "home" else m.group(1))
    m = re.match(r"^(?:list|show)\s+(?:the\s+)?(?:files|contents|items)\s+(?:in|of|from)\s+(.+)$", t, re.I)
    if m:
        return _d("list_dir", path=m.group(1))
    m = re.match(r"^(?:find|search\s+for|locate)\s+(?:the\s+)?files?\s+(?:named\s+|called\s+)?(.+)$", t, re.I)
    if m:
        return _d("find_files", pattern=m.group(1))
    m = re.match(r"^(?:read|show|cat)\s+(?:the\s+)?file\s+(.+)$", t, re.I)
    if m:
        return _d("read_file", path=m.group(1))


def r_apps(t, ctx):
    m = re.match(r"^(?:close|quit|exit|kill)\s+(?:the\s+)?(.+)$", t, re.I)
    if m:
        return _d("close_app", name=m.group(1))
    m = re.match(r"^(?:open|launch|start|run)\s+(?:the\s+)?(.+?)(?:\s+app)?$", t, re.I) or \
        re.match(r"^(.+?)\s+(?:open|launch)$", t, re.I)
    if m:
        return _d("open_app", name=m.group(1))


def r_chat(t, ctx):
    name = ctx.cfg.get("name", "Boss")
    if re.fullmatch(r"(?:hi|hello|hey|vanakkam|yo)(?:\s+there)?", t, re.I):
        return _say(f"At your service, {name}. Tell me what to do on this PC. Say 'help' to see what I understand right now.")
    if re.fullmatch(r"(?:help|what can you do|commands|\?)", t, re.I):
        return _say(HELP)
    if re.fullmatch(r"(?:thanks|thank you|nandri)", t, re.I):
        return _say("Anytime.")


def r_personal(t, ctx):
    """Profile, GitHub and WhatsApp commands."""
    m = re.match(r"^(?:search|find)\s+(?:in\s+)?whatsapp(?:\s+chats?)?\s+(?:for\s+)?(.+)$", t, re.I) or \
        re.match(r"^whatsapp\s+(?:search|find)\s+(.+)$", t, re.I)
    if m:
        query, chat = m.group(1).strip(), ""
        c = re.match(r"^(.+?)\s+in\s+(?:chat\s+)?(.+)$", query, re.I)
        if c:
            query, chat = c.group(1).strip(), c.group(2).strip()
        return _d("whatsapp_search", query=query, chat=chat)
    m = re.fullmatch(r"(?:latest|recent|last)\s+whatsapp(?:\s+messages)?(?:\s+(?:from|in|with)\s+(.+))?", t, re.I)
    if m:
        return _d("whatsapp_search", query="", chat=(m.group(1) or "").strip())
    if re.fullmatch(r"(?:(?:list|show)\s+)?(?:my\s+)?whatsapp\s+chats", t, re.I):
        return _d("whatsapp_chats")
    m = re.match(r"^import\s+whatsapp(?:\s+chat)?\s+(?:from\s+)?(.+)$", t, re.I)
    if m:
        return _d("whatsapp_import", path=m.group(1).strip())
    if re.fullmatch(r"(?:(?:show|list)\s+)?(?:my\s+)?(?:(?:latest|recent)\s+)?github\s+(?:repos|repositories|works?|projects)", t, re.I):
        return _d("github_repos")
    m = re.match(r"^(?:(?:show|read)\s+)?(?:the\s+)?readme\s+(?:of|for)\s+(\S+)$", t, re.I)
    if m:
        return _d("github_readme", repo=m.group(1))
    m = re.match(r"^(?:github\s+)?(?:(?:latest|recent)\s+)?commits\s+(?:of|in|for)\s+(\S+)$", t, re.I)
    if m:
        return _d("github_commits", repo=m.group(1))
    m = re.match(r"^my\s+github(?:\s+(?:username|name|id))?\s+(?:is|=)\s+(\S+)$", t, re.I)
    if m:
        return _d("set_profile", field="github", value=m.group(1))
    m = re.match(r"^my\s+name\s+is\s+(.+)$", t, re.I)
    if m:
        return _d("set_profile", field="name", value=m.group(1))
    m = re.match(r"^add\s+(?:to\s+)?(?:my\s+)?routine\s+(\d{1,2}[:.]\d{2}(?:\s?[ap]m)?)\s+(.+)$", t, re.I)
    if m:
        return _d("add_routine", time=m.group(1), what=m.group(2))
    m = re.match(r"^(?:save|add)\s+folder\s+(\S+)\s+(?:as\s+|at\s+)?(.+)$", t, re.I)
    if m:
        return _d("add_folder", label=m.group(1), path=m.group(2))
    m = re.match(r"^add\s+contact\s+(.+?)(?:\s*[:\-]\s*(.+))?$", t, re.I)
    if m:
        return _d("add_contact", name=m.group(1), note=m.group(2) or "")
    if re.fullmatch(r"(?:show\s+|what(?:'s| is)\s+)?(?:my\s+)?(?:profile|routine)", t, re.I):
        return _d("profile_show")


# Order matters: specific rules before the generic "open X" / "search X" ones.
RULES: List[Rule] = [r_power, r_command, r_volume, r_brightness, r_media, r_screen, r_clipboard, r_timer,
                     r_calc, r_personal, r_memory, r_info, r_time, r_search, r_url, r_files, r_apps, r_chat]


class OfflineBrain(Brain):
    label = "Offline commands (no AI model)"

    def decide(self, ctx, history) -> Decision:
        last = history[-1]
        if last["role"] == "tool":
            return _say(last["content"])
        t = normalize(last["content"])
        for rule in RULES:
            out = rule(t, ctx)
            if out:
                return out
        return _say("I didn't understand that without an AI model. Say 'help' for what I can do, "
                    "or connect Ollama so I can handle free-form requests.")
