"""Small language model (<= 9B) and embedding model behind an OpenAI-compatible API (Ollama by default)."""
from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
MODEL = os.getenv("CHAT_MODEL", "qwen3:8b")
EMBED_MODEL = os.getenv("CHAT_EMBED_MODEL", "bge-m3")
_client = OpenAI(base_url=os.getenv("CHAT_BASE_URL", "http://localhost:11434/v1"),
                 api_key=os.getenv("CHAT_API_KEY", "ollama"), timeout=float(os.getenv("CHAT_TIMEOUT", "300")))
THINK = re.compile(r"<think>.*?</think>", re.S)


def chat(system: str, user: str, temperature: float = 0.0) -> str:
    # "/no_think" switches Qwen3 to direct answers (much faster on CPU); other models ignore it
    resp = _client.chat.completions.create(
        model=MODEL, temperature=temperature,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user + "\n/no_think"}])
    return THINK.sub("", resp.choices[0].message.content or "").strip()


def embed(texts: list[str]) -> np.ndarray:
    """L2-normalised embeddings, shape (len(texts), dim)."""
    resp = _client.embeddings.create(model=EMBED_MODEL, input=texts)
    v = np.array([d.embedding for d in resp.data], dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)
