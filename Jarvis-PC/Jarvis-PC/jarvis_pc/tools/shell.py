"""Shell access. Always asks first, and obviously destructive commands are refused outright."""
from __future__ import annotations

from .. import platform_ops as P
from .. import safety
from . import tool


def _check(ctx, args):
    risk, reason = safety.check_command(str(args.get("command", "")))
    if risk == safety.BLOCKED:
        raise PermissionError(f"command refused: {reason}")
    return risk, f"Run: {str(args['command']).strip()}"


@tool("run_command", "Run a shell command on the PC and return its output. Always needs the user's approval.",
      {"command": "the command line"}, risk=safety.CONFIRM, checker=_check)
def run_command(ctx, command):
    rc, out = P.run(str(command), timeout=30, shell=True, cwd=str(ctx.roots()[0]))
    out = out or "(no output)"
    return f"exit code {rc}\n{out}"
