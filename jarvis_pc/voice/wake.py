"""Spot "Hey Jarvis" at the start of what was heard. The web screen uses the same rule."""
from __future__ import annotations

import re
from typing import NamedTuple

_WAKE = re.compile(
    r"^[\s,.!?]*(?:(?:hey|hi|hai|hello|ok|okay|ae|ey|yo)[\s,.!?]+)?"
    r"(?:(?:jarvis|jarvish|jarwis|jar[\s-]?(?:vis|vish|wis|ves|vas))(?![a-z])|ஜார்விஸ்|ஜார்விஷ்|ஜார்வீஸ்)"
    r"[\s,.!?:;-]*", re.IGNORECASE)


class Wake(NamedTuple):
    woke: bool
    command: str


def parse_wake(text) -> Wake:
    """Only speech that starts with the wake word counts; the same word in the middle of a sentence does not."""
    s = str(text or "")
    m = _WAKE.match(s)
    return Wake(True, s[m.end():].strip()) if m else Wake(False, "")
