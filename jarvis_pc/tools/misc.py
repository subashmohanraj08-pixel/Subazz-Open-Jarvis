"""Small utilities: date/time and a safe calculator."""
from __future__ import annotations

import ast
import operator
import time

from . import tool

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e9):
            raise ValueError("that power is too large")
        return _OPS[type(node.op)](left, right)
    raise ValueError("only numbers and + - * / // % ** ( ) are allowed")


@tool("time_now", "Get the current date and time.", readonly=True)
def time_now(ctx):
    return time.strftime("%A, %d %B %Y, %I:%M %p")


@tool("calculate", "Evaluate an arithmetic expression, e.g. (12+8)*3.", {"expression": "the expression"}, readonly=True)
def calculate(ctx, expression):
    expr = str(expression).strip()
    if not expr or len(expr) > 200:
        return "ERROR: give an expression up to 200 characters."
    try:
        result = _eval(ast.parse(expr.replace("^", "**"), mode="eval"))
    except ZeroDivisionError:
        return "ERROR: division by zero."
    except (ValueError, SyntaxError, TypeError) as e:
        return f"ERROR: {e}"
    if isinstance(result, float):
        result = int(result) if result.is_integer() and abs(result) < 1e15 else round(result, 10)
    text = str(result)
    return f"{expr} = {text if len(text) < 60 else text[:57] + '...'}"
