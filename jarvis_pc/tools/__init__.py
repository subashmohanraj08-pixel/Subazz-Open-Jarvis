"""Tool registry. A tool is a plain function plus a description the AI can read."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple

from .. import safety

MAX_RESULT = 6000


@dataclass
class Tool:
    name: str
    description: str
    params: Dict[str, str]
    fn: Callable[..., Any]
    risk: str = safety.SAFE              # SAFE runs straight away, CONFIRM asks you first
    readonly: bool = False               # read-only tools skip approval even when confirm_level = "all"
    checker: Optional[Callable[[Any, Dict[str, Any]], Tuple[str, str]]] = None  # (ctx, args) -> (risk, reason)


REGISTRY: Dict[str, Tool] = {}
_loaded = False


def tool(name: str, description: str, params: Optional[Dict[str, str]] = None,
         risk: str = safety.SAFE, readonly: bool = False, checker=None):
    """Decorator: register a function as a Jarvis tool.  fn(ctx, **args) -> str"""
    def deco(fn):
        REGISTRY[name] = Tool(name, description, dict(params or {}), fn, risk, readonly, checker)
        return fn
    return deco


def load_all() -> Dict[str, Tool]:
    global _loaded
    if not _loaded:
        from . import files, github, memory, misc, profile, shell, system, timers, web, whatsapp  # noqa: F401
        _loaded = True
    return REGISTRY


def catalog() -> str:
    lines = []
    for t in load_all().values():
        args = ", ".join(f"{k}: {v}" for k, v in t.params.items())
        lines.append(f"- {t.name}({args}): {t.description}")
    return "\n".join(lines)


def assess(ctx, name: str, args: Dict[str, Any]) -> Tuple[str, str]:
    """Decide whether a call is safe, needs approval, or is blocked. Returns (risk, reason)."""
    t = load_all()[name]
    clean = {k: v for k, v in (args or {}).items() if k in t.params}
    try:
        if t.checker:
            return t.checker(ctx, clean)
    except PermissionError as e:
        return safety.BLOCKED, str(e)
    except Exception as e:  # a checker that crashes must never mean "allowed"
        return safety.BLOCKED, f"could not validate the arguments ({e})"
    return t.risk, f"Run {name}"


def execute(ctx, name: str, args: Dict[str, Any]) -> str:
    t = load_all()[name]
    clean = {k: v for k, v in (args or {}).items() if k in t.params}
    try:
        out = t.fn(ctx, **clean)
    except TypeError as e:
        return f"ERROR: bad arguments for {name} ({e}). Expected: {', '.join(t.params) or 'none'}."
    except PermissionError as e:
        return f"BLOCKED: {e}"
    except Exception as e:
        return f"ERROR: {type(e).__name__}: {e}"
    text = str(out)
    return text if len(text) <= MAX_RESULT else text[:MAX_RESULT] + f"\n... (cut, {len(text) - MAX_RESULT} more characters)"
