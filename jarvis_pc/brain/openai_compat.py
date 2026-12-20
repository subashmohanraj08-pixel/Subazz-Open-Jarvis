"""Any OpenAI-compatible server: LM Studio, llama.cpp, vLLM, or a cloud API if you choose to add a key."""
from __future__ import annotations

from typing import Optional

from .base import Brain, BrainError, Decision, build_messages, http_json, parse_decision


class OpenAICompatBrain(Brain):
    def __init__(self, url: str, model: str, key: str = ""):
        self.url = url.rstrip("/")
        self.model = model
        self.key = key
        self.label = f"OpenAI-compatible ({model})"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    @classmethod
    def probe(cls, cfg) -> Optional["OpenAICompatBrain"]:
        key = cfg.get("openai_key", "")
        try:
            data = http_json(cfg["openai_url"].rstrip("/") + "/models",
                             headers={"Authorization": f"Bearer {key}"} if key else None, timeout=1.5)
        except BrainError:
            return None
        ids = [m.get("id") for m in data.get("data", []) if m.get("id")]
        want = cfg["openai_model"]
        model = want if want in ids or not ids else ids[0]
        return cls(cfg["openai_url"], model, key)

    def decide(self, ctx, history) -> Decision:
        payload = {"model": self.model, "messages": build_messages(ctx, history), "temperature": 0.2}
        data = http_json(self.url + "/chat/completions", payload, headers=self._headers(), timeout=180)
        try:
            return parse_decision(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            raise BrainError("unexpected reply from the model server")
