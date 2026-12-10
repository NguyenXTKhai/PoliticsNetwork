"""One-off preparation for the chatbot (run after src/load_neo4j.py).

1. (optional, --gds) Neo4j GDS: write pagerank (diplomatic edges), community (Louvain) and core (k-core number) onto every node.
2. Vector index of the evidence sentences (bge-m3 via Ollama) -> data/index/evidence.npz

Usage:
    python app/prepare.py            # evidence index only
    python app/prepare.py --gds      # also recompute graph metrics with GDS
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import graph  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data" / "index" / "evidence.npz"


def write_gds() -> None:
    sym = {t for t, (_, s, _) in graph.REL.items() if s}
    diplo = {t: {"orientation": "UNDIRECTED" if t in sym else "NATURAL", "properties": "weight"} for t in graph.DIPLO}
    every = {t: {"orientation": "UNDIRECTED", "properties": "weight"} for t in graph.REL}
    with graph.driver().session() as s:
        for name, rels in (("chat_diplo", diplo), ("chat_all", every)):
            s.run("CALL gds.graph.drop($n, false) YIELD graphName RETURN graphName", n=name).consume()
            s.run("CALL gds.graph.project($n, 'Entity', $rels)", n=name, rels=rels).consume()
        s.run("MATCH (n:Entity) REMOVE n.pagerank, n.community, n.core_number").consume()
        r = s.run("""CALL gds.pageRank.write('chat_diplo', {relationshipWeightProperty: 'weight', writeProperty: 'pagerank'})
                     YIELD nodePropertiesWritten RETURN nodePropertiesWritten""").single()
        print("pagerank  ", r[0], "nodes")
        r = s.run("""CALL gds.louvain.write('chat_all', {relationshipWeightProperty: 'weight', writeProperty: 'community'})
                     YIELD communityCount, modularity RETURN communityCount, modularity""").single()
        print(f"louvain    {r[0]} communities, modularity {r[1]:.3f}")
        r = s.run("""CALL gds.kcore.write('chat_all', {writeProperty: 'core_number'})
                     YIELD degeneracy RETURN degeneracy""").single()
        print("k-core     degeneracy (max core)", r[0])
        for name in ("chat_diplo", "chat_all"):
            s.run("CALL gds.graph.drop($n) YIELD graphName RETURN graphName", n=name).consume()


def build_index(batch: int = 64) -> None:
    import llm
    edges = json.loads((ROOT / "data" / "graph" / "edges.json").read_text(encoding="utf-8"))
    meta, seen = [], set()
    for e in edges:
        for ev in e.get("evidence") or []:
            key = (ev["sentence"], e["source"], e["target"], e["type"])
            if key not in seen:
                seen.add(key)
                meta.append({"sentence": ev["sentence"], "url": ev["url"], "date": ev["date"],
                             "source": e["source"], "target": e["target"], "type": e["type"]})
    texts = sorted({m["sentence"] for m in meta})
    pos = {t: i for i, t in enumerate(texts)}
    vecs = []
    for i in range(0, len(texts), batch):
        vecs.append(llm.embed(texts[i:i + batch]))
        print(f"\rembedding {min(i + batch, len(texts))}/{len(texts)}", end="", flush=True)
    print()
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(INDEX, vectors=np.vstack(vecs).astype(np.float16), texts=np.array(texts),
                        meta=np.array(json.dumps([dict(m, row=pos[m["sentence"]]) for m in meta])))
    print(f"{len(texts)} sentences, {len(meta)} (sentence, edge) pairs -> {INDEX.relative_to(ROOT)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    # load_neo4j.py already sets pagerank/community/core_number from node_metrics.csv
    ap.add_argument("--gds", action="store_true", help="recompute metrics with GDS instead")
    ap.add_argument("--skip-embed", action="store_true")
    a = ap.parse_args()
    if a.gds:
        write_gds()
    if not a.skip_embed:
        build_index()
