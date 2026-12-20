"""Local models through Ollama (https://ollama.com). Nothing leaves your PC."""
from __future__ import annotations

from typing import List, Optional

from .base import Brain, BrainError, Decision, build_messages, http_json, parse_decision


class OllamaBrain(Brain):
    def __init__(self, url: str, model: str):
        self.url = url.rstrip("/")
        self.model = model
        self.label = f"Ollama ({model})"

    @staticmethod
    def models(url: str, timeout: float = 1.5) -> List[str]:
        data = http_json(url.rstrip("/") + "/api/tags", timeout=timeout)
        return [m.get("name", "") for m in data.get("models", []) if m.get("name")]

    @classmethod
    def probe(cls, cfg) -> Optional["OllamaBrain"]:
        try:
            names = cls.models(cfg["ollama_url"])
        except BrainError:
            return None
        if not names:
            return None
        want = cfg["ollama_model"]
        model = want if want in names or f"{want}:latest" in names else names[0]
        return cls(cfg["ollama_url"], model)

    def decide(self, ctx, history) -> Decision:
        payload = {"model": self.model, "messages": build_messages(ctx, history), "stream": False,
                   "format": "json", "options": {"temperature": 0.2}}
        data = http_json(self.url + "/api/chat", payload, timeout=180)
        try:
            return parse_decision(data["message"]["content"])
        except (KeyError, TypeError):
            raise BrainError("unexpected reply from Ollama")
