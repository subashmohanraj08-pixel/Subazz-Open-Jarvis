"""Spot "Hey Jarvis" at the start of what was heard. The web screen uses the same rule."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import NamedTuple

_WAKE = re.compile(
    r"^[\s,.!?]*(?:(?:hey|hi|hai|hello|ok|okay|ae|ey|yo)[\s,.!?]+)?"
    r"(?:(?:jarvis|jarvish|jarwis|jar[\s-]?(?:vis|vish|wis|ves|vas))(?![a-z])|ஜார்விஸ்|ஜார்விஷ்|ஜார்வீஸ்)"
    r"[\s,.!?:;-]*", re.IGNORECASE)


# The small offline model often writes "Hey Jarvis" as something close ("hey job is", "hey jar this").
# These are only accepted right after a greeting word, so ordinary talk is still ignored.
_GREETING = re.compile(r"^[\s,.!?]*(?:hey|hi|hai|hello|ok|okay|ae|ey|yo)\b", re.IGNORECASE)
_WORD = re.compile(r"[a-z']+", re.IGNORECASE)
_HEARD_AS = {"jobis", "jobiz", "jawis", "jarbis", "jarvice", "jarvist", "charvis"}
_SIMILAR = 0.65
_CLOSE = 0.8


def _sounds_like_jarvis(word: str) -> bool:
    word = word.lower().replace("'", "")
    return word in _HEARD_AS or SequenceMatcher(None, word, "jarvis").ratio() >= _SIMILAR


def _fuzzy(s: str) -> Wake:
    g = _GREETING.match(s)
    if not g:
        return Wake(False, "")
    words = list(_WORD.finditer(s, g.end()))
    # "jarvi lock": one close word wins, so it does not swallow the command. "jar this" is two words.
    if words and SequenceMatcher(None, words[0].group().lower(), "jarvis").ratio() >= _CLOSE:
        order = (1, 2)
    else:
        order = (2, 1)
    for count in order:
        if len(words) >= count and _sounds_like_jarvis("".join(w.group() for w in words[:count])):
            return Wake(True, s[words[count - 1].end():].lstrip(" ,.!?:;-").strip())
    return Wake(False, "")


class Wake(NamedTuple):
    woke: bool
    command: str


def parse_wake(text) -> Wake:
    """Only speech that starts with the wake word counts; the same word in the middle of a sentence does not."""
    s = str(text or "")
    m = _WAKE.match(s)
    return Wake(True, s[m.end():].strip()) if m else _fuzzy(s)
