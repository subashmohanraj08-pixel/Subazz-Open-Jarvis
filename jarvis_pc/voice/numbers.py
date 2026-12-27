"""Turn spoken numbers into digits: the offline recogniser writes "volume forty", the commands expect "volume 40"."""
from __future__ import annotations

import re

_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_WORDS = set(_UNITS) | set(_TENS) | {"hundred"}
_TOKEN = re.compile(r"[A-Za-z']+|\d+|[^\sA-Za-z\d]")


def _value(words):
    total, current = 0, 0
    for w in words:
        if w in _UNITS:
            current += _UNITS[w]
        elif w in _TENS:
            current += _TENS[w]
        elif w == "hundred":
            current = max(current, 1) * 100
    return total + current


def digits(text: str) -> str:
    """"set volume to forty five" -> "set volume to 45". Other words are left alone."""
    out, run = [], []

    def flush():
        if run:
            # "twenty five" is one number, but "five ten" would be two: start a new number when the tens/units repeat
            groups, group = [], []
            for w in run:
                if group and ((w in _UNITS and group[-1] in _UNITS) or (w in _TENS and group[-1] in _TENS | set(_UNITS))
                              or (w in _UNITS and group[-1] in _TENS and w == "zero")):
                    groups.append(group)
                    group = []
                group.append(w)
            groups.append(group)
            out.extend(str(_value(g)) for g in groups)
            run.clear()

    for tok in _TOKEN.findall(text or ""):
        if tok.lower() in _WORDS:
            run.append(tok.lower())
            continue
        flush()
        out.append(tok)
    flush()
    return re.sub(r"\s+([,.!?:;%])", r"\1", " ".join(out)).strip()
