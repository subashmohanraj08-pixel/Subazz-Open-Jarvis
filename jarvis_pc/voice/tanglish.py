"""Tanglish replies for the voice assistant (Tamil written in English letters, mixed with English tech words).

Two paths:
  * AI brains (Ollama / online): `PROMPT` is added to their instructions, so they answer in Tanglish themselves.
  * The offline brain and the fixed messages: `localize()` rewrites the English replies Jarvis already has.
A reply that is already Tanglish does not match any rule here, so it passes through untouched.
"""
from __future__ import annotations

import re
from typing import Callable, List, Tuple

PROMPT = (
    "- VOICE MODE: you are being spoken aloud. Reply in casual Tanglish: Tamil written in English letters, "
    "mixed with normal English tech words (for example: \"Chrome open pannitten, Boss.\"). Keep it to one or two "
    "short sentences, no lists, no markdown, no emoji. Never use Tamil script."
)

NEEDS_APPROVAL = "Idhu ungaloda approval venum, adhanaala naan pannala. Jarvis screen la kelunga."
PRIVATE = "Private details ah naan pesi solla maaten. Jarvis screen la kelunga."
FAILED = "Sorry, edho thappa poiduchu. Marupadiyum try pannunga."
DIDNT_UNDERSTAND = "Enakku purila. Konjam vera maathiri sollunga."

_Rule = Tuple["re.Pattern[str]", Callable[["re.Match[str]"], str], bool]


def _r(pattern: str, out) -> _Rule:
    """A rule matches one sentence. A pattern ending in `.*$` swallows the rest of a longer reply (`whole`)."""
    fn = out if callable(out) else (lambda m, s=out: m.expand(s))
    whole = pattern.endswith(".*$")
    return re.compile(pattern, re.I | re.S if whole else re.I), fn, whole


_MEDIA = {"play pause": "Play/pause pannitten.", "next": "Adutha paatu pottachu.",
          "previous": "Munnadi paatu pottachu.", "stop": "Music stop pannitten."}
_SEARCH = {"google": "Google", "youtube": "YouTube", "bing": "Bing", "duckduckgo": "DuckDuckGo"}


def _duration(text: str) -> str:
    names = {"h": "mani neram", "m": "nimisham", "s": "vinaadi"}
    return " ".join(f"{n} {names[u]}" for n, u in re.findall(r"(\d+)([hms])", text)) or text


_RULES: List[_Rule] = [
    # greetings
    _r(r"^At your service, (.+?)\..*$", r"Sollunga \1, naan ready."),
    _r(r"^Anytime\.?$", "Paravaa illa!"),
    # approvals and failures
    _r(r"^That needs your approval.*$", NEEDS_APPROVAL),
    _r(r"^I do not read private details aloud.*$", PRIVATE),
    _r(r"^Sorry, something went wrong with that\.?$", FAILED),
    _r(r"^I didn't understand that without an AI model.*$", DIDNT_UNDERSTAND),
    _r(r"^DENIED.*$", "Idhu ungaloda approval venum, adhanaala naan pannala."),
    _r(r"^BLOCKED.*$", "Idhai naan pannave koodaadhu."),
    # apps
    _r(r"^Opened (https?://\S+)\.?$", "Page open pannitten."),
    _r(r"^Opened (.+?)\.?$", r"\1 open pannitten."),
    _r(r"^Could not find an app called '(.+?)' on this system\.?$", r"\1 nu oru app enaku kedaikala."),
    _r(r"^Could not open '(.+?)'.*$", r"\1 ah open panna mudiyala."),
    _r(r"^Asked (.+?) to (?:close|quit)\.?$", r"\1 ah close panna sollitten."),
    _r(r"^No running process named '(.+?)' found\.?$", r"\1 odave illa, close panna onnum illa."),
    # sound and screen
    _r(r"^Volume up\.?$", "Volume ah koottitten."),
    _r(r"^Volume down\.?$", "Volume ah kuraichitten."),
    _r(r"^Toggled mute\.?$", "Mute maathitten."),
    _r(r"^Muted\.?$", "Mute pannitten."),
    _r(r"^Unmuted\.?$", "Unmute pannitten."),
    _r(r"^Volume set to (?:about )?(\d+)%\.?$", r"Volume ah \1 percent ku vachitten."),
    _r(r"^Brightness set to (\d+)%\.?$", r"Brightness ah \1 percent ku vachitten."),
    _r(r"^Media: (.+?)\.?$", lambda m: _MEDIA.get(m.group(1).lower(), f"Media {m.group(1)} pannitten.")),
    _r(r"^Locked\.?$", "Screen lock pannitten."),
    _r(r"^Screenshot saved to .*$", "Screenshot eduthutten. Pictures la Jarvis folder la irukku."),
    _r(r"^Could not take a screenshot.*$", "Screenshot edukka mudiyala."),
    _r(r"^Notification sent\.?$", "Notification anuppitten."),
    # timers and reminders
    _r(r"^Timer #\d+ set for (.+?): (.+?)\.?$", lambda m: f"{_duration(m.group(1))} ku timer vachitten."),
    _r(r"^(.+?) is done\.?$", r"\1 mudinjiduchu, Boss."),
    _r(r"^No timers running\.?$", "Timer onnum odala."),
    _r(r"^Cancelled timer #(\d+)\.?$", r"Timer \1 cancel pannitten."),
    # web
    _r(r"^Searched (\w+) for '(.+?)'\.?$", lambda m: f"{_SEARCH.get(m.group(1).lower(), m.group(1))} la {m.group(2)} search pannitten."),
    # memory
    _r(r"^Got it\. I'll remember that (.+?) is (.+?)\.?$", r"Sari, \1 \2 nu gnabagam vechukiren."),
    _r(r"^Note saved\.?$", "Note save pannitten."),
    _r(r"^Forgot (.+?)\.?$", r"\1 ah marandhuten."),
    _r(r"^Saved (name|github|city|timezone|language|[a-z_ ]+): (.+)$", lambda m: f"{m.group(1)} save pannitten."),
    _r(r"^Saved contact (.+?)\.?$", r"\1 contact save pannitten."),
    # files
    _r(r"^Folder ready: .*$", "Folder ready."),
    _r(r"^Moved (.+?) to the trash.*$", r"\1 ah trash ku anuppitten."),
    _r(r"^Moved .* to .*$", "Move pannitten."),
    _r(r"^Wrote \d+ characters to .*$", "File ezhuthitten."),
    # system info
    _r(r"^.*Battery: (\d+)% \((charging|on battery)\).*$", lambda m: f"Battery {m.group(1)} percent, "
       + ("charge aagitu irukku." if m.group(2) == "charging" else "charger la illa.")),
    _r(r"^.*Battery: none detected.*$", "Indha PC la battery illa."),
]

_TIME = re.compile(r"^(\w+), (\d{1,2} \w+ \d{4}), (\d{1,2}:\d{2} ?(?:AM|PM))$", re.I)
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def _one(text: str, whole_only: bool = False) -> str:
    text = text.strip()
    for pattern, fn, whole in _RULES:
        if whole_only and not whole:
            continue
        m = pattern.match(text)
        if m:
            return fn(m)
    m = _TIME.match(text)
    if m:
        return f"Ippo {m.group(3)}. Indru {m.group(1)}, {m.group(2)}."
    return text


def localize(text: str, style: str = "tanglish") -> str:
    """Spoken version of a reply. Anything that is not in the phrasebook is returned as it was."""
    text = str(text or "").strip()
    if style != "tanglish" or not text:
        return text
    parts = _SENTENCES.split(text)
    if len(parts) == 1:
        return _one(text)
    whole = _one(text, whole_only=True)      # e.g. a greeting followed by a long help text
    if whole != text:
        return whole
    if all(len(p) < 160 for p in parts):
        return " ".join(_one(p) for p in parts)
    return text
