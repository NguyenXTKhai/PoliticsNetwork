"""Chatbot web app.   uvicorn app.server:app --port 8001   ->   http://localhost:8001"""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent))
import graph  # noqa: E402
import rag  # noqa: E402
from linker import NODES, pp  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="Diplomacy GraphRAG chatbot")


class Turn(BaseModel):
    question: str
    answer: str | None = None
    entities: list[dict] = []


class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    history: list[Turn] = Field(default=[], max_length=10)


def _guard(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001  (Neo4j / Ollama down -> readable message in the UI)
        raise HTTPException(503, f"{type(e).__name__}: {e}") from e


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/api/chat")
def chat(req: Ask):
    return _guard(rag.answer, req.question, [t.model_dump() for t in req.history])


@app.get("/api/entity/{eid}")
def entity(eid: str):
    if eid not in NODES:
        raise HTTPException(404, "unknown entity")
    prof = _guard(graph.profile, eid)
    prof["graph"] = _guard(rag.subgraph, [eid], extra=graph.ego(eid), focus=[eid])
    return prof


@app.get("/api/search")
def search(q: str):
    k = pp.vn_norm(q).lower().strip()
    if len(k) < 2:
        return []
    hits = [n for n in NODES.values()
            if k in n["name"].lower() or k in pp.vn_norm(n.get("name_vi") or "").lower()]
    hits.sort(key=lambda n: (not n["name"].lower().startswith(k), -n.get("degree", 0)))
    return [{"id": n["id"], "name": n["name"], "name_vi": n.get("name_vi"), "label": n["label"]} for n in hits[:10]]


@app.get("/api/overview")
def overview():
    out = _guard(graph.overview)
    out["model"], out["relations"] = rag.llm.MODEL, {t: v[0] for t, v in graph.REL.items()}
    return out
