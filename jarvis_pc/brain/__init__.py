"""Brains decide what to do next. Pick one with choose_brain()."""
from __future__ import annotations

from .base import Brain, BrainError, Decision, parse_decision
from .offline import OfflineBrain
from .ollama import OllamaBrain
from .openai_compat import OpenAICompatBrain

__all__ = ["Brain", "BrainError", "Decision", "parse_decision", "OfflineBrain", "OllamaBrain",
           "OpenAICompatBrain", "FallbackBrain", "choose_brain"]


class FallbackBrain(Brain):
    """Use the AI model; if it fails mid-conversation, quietly use the offline rules instead."""

    def __init__(self, primary: Brain, fallback: Brain):
        self.primary, self.fallback = primary, fallback
        self.last_error = ""

    @property
    def label(self) -> str:  # type: ignore[override]
        return self.primary.label if not self.last_error else f"{self.primary.label}, unreachable: using offline rules"

    def decide(self, ctx, history):
        try:
            decision = self.primary.decide(ctx, history)
            self.last_error = ""
            return decision
        except BrainError as e:
            self.last_error = str(e)
            return self.fallback.decide(ctx, history)


def choose_brain(cfg) -> Brain:
    mode = cfg.get("brain", "auto")
    offline = OfflineBrain()
    if mode == "offline":
        return offline
    if mode in ("auto", "ollama"):
        found = OllamaBrain.probe(cfg)
        if found:
            return FallbackBrain(found, offline)
    if mode in ("auto", "openai"):
        found = OpenAICompatBrain.probe(cfg)
        if found:
            return FallbackBrain(found, offline)
    return offline
