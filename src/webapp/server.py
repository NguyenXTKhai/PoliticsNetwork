"""Step 8 - Web interface of the chatbot.

Usage:
    python src/webapp/server.py            # then open http://127.0.0.1:8000
    python src/webapp/server.py --no-llm   # keyword planner and template answers only
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from chatbot.engine import Chatbot  # noqa: E402
from chatbot.graph import Result  # noqa: E402
from chatbot.plan import DIPLOMATIC  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="Mạng lưới ngoại giao")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
bot: Chatbot
busy = threading.Lock()  # one question at a time: the model runs on one small GPU


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=400)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/status")
def status() -> dict:
    return {"model": bot.llm.model if bot.find_llm() else None, "nodes": len(bot.lk.nodes), "edges": len(bot.lk.edges),
            "sentences": sum(len(e["evidence"]) for e in bot.lk.edges if e["type"] in DIPLOMATIC),
            "from": min(x["date"] for e in bot.lk.edges for x in e["evidence"]), "to": bot.lk.today}


@app.post("/api/ask")
def ask(q: Question) -> StreamingResponse:
    """One JSON object per line: the plan, then the result from the graph, then the summary."""
    def run():
        with busy:
            try:
                bot.find_llm()
                for stage, r in bot.stream(q.question.strip()):
                    yield json.dumps({"stage": stage, "data": r}, ensure_ascii=False) + "\n"
            except Exception as e:  # noqa: BLE001 - the page must get an answer
                print(f"error on {q.question!r}: {type(e).__name__}: {e}", file=sys.stderr)
                yield json.dumps({"stage": "error", "data": type(e).__name__}) + "\n"
    return StreamingResponse(run(), media_type="application/x-ndjson")


def short(q: str) -> dict:
    n = bot.lk.nodes[q]
    return {"id": q, "name": bot.lk.name(q), "label": n["label"]}


@app.get("/api/search")
def search(q: str) -> list[dict]:
    from chatbot.linker import strip_tones
    key = strip_tones(q.strip())
    if len(key) < 2:
        return []
    hits = [i for i, n in bot.lk.nodes.items() if key in strip_tones(f"{bot.lk.name(i)} | {n['name']} | {n.get('name_vi') or ''}")]
    linked = [m.id for m in bot.lk.link(q)[0]]
    hits.sort(key=lambda i: -bot.lk.rank.get(i, 0))
    return [short(i) for i in list(dict.fromkeys(linked + hits))[:8]]


@app.get("/api/node/{node_id}")
def node(node_id: str) -> dict:
    """The portrait of a node: offices, network position, relations by type, partners and recent news."""
    if node_id not in bot.lk.nodes:
        raise HTTPException(404)
    res = Result()
    bot.graph._profile(res, node_id, "", "")
    props, partners, months, news = res.table[0]["props"], {}, Counter(), []
    for e in bot.lk.edges:
        if node_id not in (e["source"], e["target"]) or not e["evidence"]:
            continue
        other = e["target"] if e["source"] == node_id else e["source"]
        if e["type"] in DIPLOMATIC:
            p = partners.setdefault(other, short(other) | {"n": 0, "types": Counter()})
            p["n"] += e["weight"]
            p["types"][e["type"]] += e["weight"]
        months.update(x["date"][:4] for x in e["evidence"])
        news += [x | {"type": e["type"], "other": bot.lk.name(other)} for x in e["evidence"]]
    news.sort(key=lambda x: x["date"], reverse=True)
    seen: set[str] = set()
    news = [x for x in news if not (x["sentence"] in seen or seen.add(x["sentence"]))][:6]
    offices = []
    if bot.lk.nodes[node_id]["label"] == "Person":
        offices = [{"title": e.get("title", ""), "of": short(e["target"]), "terms": e["terms"]}
                   for e in bot.lk.edges if e["source"] == node_id and e["type"] in ("LEADER_OF", "AMBASSADOR_OF")]
    else:
        offices = [{"title": r.title, "of": short(r.s), "terms": r.terms} for r in res.rows if r.type == "LEADER_OF"]
    offices.sort(key=lambda o: max(o["terms"] or [""]), reverse=True)
    return short(node_id) | {
        "description": props.get("description", ""), "metrics": {k: props.get(k) for k in
            ("pagerank", "pagerank_rank", "degree_rank", "betweenness_rank", "diplo_degree", "community", "in_core", "core_number")},
        "ranked": sum(1 for v in bot.lk.rank.values() if v), "offices": offices[:5],
        "relations": [r for r in res.table[0]["relations"] if r["type"]],
        "partners": sorted(partners.values(), key=lambda p: -p["n"])[:12], "years": sorted(months.items()), "news": news}


@app.get("/api/network")
def network(limit: int = 140) -> dict:
    """The most central nodes and the diplomatic links between them."""
    top = sorted(bot.lk.nodes, key=lambda q: -bot.lk.rank.get(q, 0))[:min(max(limit, 20), 250)]
    keep, links = set(top), {}
    for e in bot.lk.edges:
        if e["type"] in DIPLOMATIC and {e["source"], e["target"]} <= keep and e["source"] != e["target"]:
            k = tuple(sorted((e["source"], e["target"])))
            x = links.setdefault(k, {"source": k[0], "target": k[1], "n": 0, "types": Counter()})
            x["n"] += e["weight"]
            x["types"][e["type"]] += e["weight"]
    with bot.graph.drv.session(default_access_mode="READ") as s:
        extra = {r["id"]: r for r in s.run("MATCH (n:Entity) WHERE n.id IN $ids RETURN n.id AS id, n.community AS community, "
                                           "n.in_core AS core, n.pagerank AS pagerank, n.pagerank_rank AS rank", ids=top).data()}
    return {"nodes": [short(q) | extra[q] for q in top], "edges": list(links.values())}


@app.get("/api/sna")
def sna() -> dict:
    d = json.loads((ROOT / "reports" / "sna.json").read_text(encoding="utf-8"))
    for lst in [*d["ranking"]["top"].values(), *d["ranking"]["top_by_language"].values(), d["core"]["members"]]:
        for x in lst:
            x["name"] = bot.lk.name(x["id"])
    by_name = {n["name"]: q for q, n in bot.lk.nodes.items()}
    for c in d["communities"]["communities"]:
        c["nucleus"] = [short(by_name[n]) for n in c["nucleus"] if n in by_name]
    return d


def main() -> None:
    global bot
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-llm", action="store_true")
    args = ap.parse_args()
    bot = Chatbot(use_llm=not args.no_llm)
    print(f"Mô hình: {bot.llm.model if bot.has_llm else 'không có (dùng bộ lập kế hoạch theo từ khóa)'}")
    print(f"Mở http://127.0.0.1:{args.port}")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
