"""Chat client for the <= 9B model: Ollama on this machine by default, or any OpenAI-compatible server (CHAT_BASE_URL)."""
from __future__ import annotations

import os
import time

import httpx
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
NUM_CTX = 4096


class LLM:
    def __init__(self) -> None:
        self.base = os.getenv("CHAT_BASE_URL") or "http://localhost:11434/v1"
        self.model = os.getenv("CHAT_MODEL") or "qwen3.5:4b"
        self.timeout = float(os.getenv("CHAT_TIMEOUT", "180"))  # seconds per call; after it the chatbot falls back to rules and templates
        self.client = OpenAI(base_url=self.base, api_key=os.getenv("CHAT_API_KEY") or "ollama", timeout=self.timeout, max_retries=1)
        self.ollama = self.base.removesuffix("/v1") if ":11434" in self.base else ""
        # Ollama leaves part of a 3 GB model on the CPU of a 4 GB card, which is about 6 times slower than all layers on the GPU
        layers = os.getenv("CHAT_GPU_LAYERS", "99")  # "auto": let Ollama decide
        self.gpu_layers: int | None = None if layers == "auto" else int(layers)
        self.calls: list[dict] = []

    def available(self) -> bool:
        try:
            ids = {m.id for m in self.client.with_options(timeout=4, max_retries=0).models.list().data}
        except Exception:  # noqa: BLE001 - any failure means "no model", the chatbot then uses rules and templates
            return False
        return self.model in ids

    def chat(self, messages: list[dict], schema: dict | None = None, max_tokens: int = 600) -> str:
        t0 = time.time()
        if self.ollama:
            text, tokens = self._ollama(messages, schema, max_tokens)
        else:
            r = self.client.chat.completions.create(model=self.model, messages=messages, temperature=0)
            text, tokens = r.choices[0].message.content or "", r.usage.total_tokens if r.usage else 0
        self.calls.append({"seconds": round(time.time() - t0, 2), "tokens": tokens})
        return text

    def _ollama(self, messages, schema, max_tokens) -> tuple[str, int]:
        """Native API: it can constrain the output to a schema, switch off thinking and set the GPU layers."""
        opts = {"temperature": 0, "seed": 0, "num_ctx": NUM_CTX, "num_predict": max_tokens}
        if self.gpu_layers is not None:
            opts["num_gpu"] = self.gpu_layers
        body = {"model": self.model, "messages": messages, "stream": False, "think": False, "options": opts}
        r = httpx.post(f"{self.ollama}/api/chat", json=body | ({"format": schema} if schema else {}), timeout=self.timeout)
        if r.status_code == 500 and self.gpu_layers is not None:  # does not fit on this GPU: let Ollama split the model
            self.gpu_layers = None
            return self._ollama(messages, schema, max_tokens)
        r.raise_for_status()
        d = r.json()
        return d["message"]["content"], d.get("prompt_eval_count", 0) + d.get("eval_count", 0)
