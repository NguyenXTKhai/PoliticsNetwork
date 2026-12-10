"""In-memory stand-ins for Neo4j and the LLM, built from data/graph/*.json.

Used by the offline tests (no Docker / Ollama needed). They mirror the return shapes of app/graph.py.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
NODES = {n["id"]: n for n in json.loads((ROOT / "data/graph/nodes.json").read_text(encoding="utf-8"))}
RAW = json.loads((ROOT / "data/graph/edges.json").read_text(encoding="utf-8"))


def _edge(e):
    ev = (e.get("evidence") or [{}])[0]
    return {"source": e["source"], "target": e["target"], "type": e["type"], "weight": e["weight"],
            "first_date": e.get("first_date"), "last_date": e.get("last_date"),
            "example": ev.get("sentence"), "url": ev.get("url")}


EDGES = [_edge(e) for e in RAW]
BY_NODE = defaultdict(list)
for e in EDGES:
    BY_NODE[e["source"]].append(e)
    BY_NODE[e["target"]].append(e)
G = nx.Graph()
G.add_edges_from((e["source"], e["target"], {"e": e}) for e in EDGES if e["type"] != "MEMBER_OF")


def neighborhood(ids, types, k=12):
    out = []
    for i in ids:
        out += sorted((e for e in BY_NODE[i] if e["type"] in types), key=lambda e: -e["weight"])[:k]
    return out


def paths(a, b, max_hops=4, n=3):
    try:
        ps = list(nx.all_shortest_paths(G, a, b))[:n]
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return []
    return [[G.edges[u, v]["e"] for u, v in zip(p, p[1:])] for p in ps if len(p) - 1 <= max_hops]


def edges_among(ids, n=80):
    s = set(ids)
    return sorted((e for e in EDGES if e["source"] in s and e["target"] in s), key=lambda e: -e["weight"])[:n]


def ego(eid, k=30):
    return sorted((e for e in BY_NODE[eid] if e["type"] != "MEMBER_OF"), key=lambda e: -e["weight"])[:k]


def make_profile(eid, diplo):
    n = dict(NODES[eid], pagerank=0.01, community=3, core=7)
    rel = defaultdict(lambda: [0, 0, 0])
    part = defaultdict(lambda: [0, set()])
    tl = Counter()
    for e in BY_NODE[eid]:
        r = rel[e["type"]]
        r[0] += 1; r[1] += e["weight"]; r[2] += e["source"] == eid
        if e["type"] in diplo:
            x = e["target"] if e["source"] == eid else e["source"]
            part[x][0] += e["weight"]; part[x][1].add(e["type"])
            if (e["last_date"] or "") >= "2016":
                tl[(e["last_date"][:4], e["type"])] += e["weight"]
    return {
        "node": n, "pr_rank": 5, "community_size": 300,
        "relations": sorted(({"type": t, "edges": v[0], "mentions": v[1], "outgoing": v[2]} for t, v in rel.items()),
                            key=lambda r: -r["mentions"]),
        "partners": [{"id": x, "name": NODES[x]["name"], "label": NODES[x]["label"], "mentions": m, "types": sorted(ts)}
                     for x, (m, ts) in sorted(part.items(), key=lambda kv: -kv[1][0])[:12]],
        "roles": [{"type": e["type"], "id": e["target"], "name": NODES[e["target"]]["name"], "title": None,
                   "first_date": e["first_date"], "last_date": e["last_date"]}
                  for e in BY_NODE[eid] if e["type"] in ("LEADER_OF", "AMBASSADOR_OF") and e["source"] == eid][:15],
        "timeline": [{"year": y, "type": t, "mentions": m} for (y, t), m in sorted(tl.items())],
    }


def overview():
    return {"nodes": [{"label": k, "n": v} for k, v in Counter(n["label"] for n in NODES.values()).most_common()],
            "edges": [{"type": k, "n": v} for k, v in Counter(e["type"] for e in EDGES).most_common()],
            "top": []}


class FakeLLM:
    """Returns a fixed Cypher for the first call and an answer citing [1] for the second."""
    MODEL = "fake-slm"
    EMBED_MODEL = "fake-embed"

    def __init__(self, cypher="MATCH (n:Entity {id: 'Q159'}) RETURN n.name AS name LIMIT 1"):
        self.cypher, self.calls = cypher, []

    def chat(self, system, user, temperature=0.0):
        self.calls.append((system, user))
        if "Cypher" in system.split("\n")[0]:
            return f"```cypher\n{self.cypher}\n```"
        return "Các nước gồm:\n- **United Kingdom** → Ukraine [1]\n- Canada [2]"

    def embed(self, texts):
        import numpy as np
        v = np.ones((len(texts), 8), dtype=np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)
