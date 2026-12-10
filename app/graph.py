"""Neo4j access for the chatbot: read-only queries, retrieval helpers, entity portrait."""
from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv
from neo4j import READ_ACCESS, GraphDatabase, unit_of_work

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

# type -> (Vietnamese label, symmetric, group); group drives the colour in the UI
REL = {
    "MET_WITH": ("Hội đàm / gặp gỡ", True, "coop"),
    "PHONE_CALL": ("Điện đàm", True, "coop"),
    "VISITED": ("Thăm chính thức", False, "coop"),
    "SIGNED_AGREEMENT": ("Ký kết", True, "coop"),
    "UPGRADED_PARTNERSHIP": ("Nâng cấp quan hệ", True, "coop"),
    "MILITARY_AID": ("Viện trợ quân sự", False, "aid"),
    "ECONOMIC_AID": ("Viện trợ kinh tế", False, "aid"),
    "SANCTIONED": ("Trừng phạt", False, "hostile"),
    "EXPELLED_DIPLOMAT": ("Trục xuất ngoại giao", False, "hostile"),
    "CONDEMNED": ("Lên án / chỉ trích", False, "hostile"),
    "SUPPORTED": ("Ủng hộ", False, "coop"),
    "PARTY_TO": ("Tham gia hiệp định", False, "struct"),
    "ATTENDED": ("Dự sự kiện", False, "struct"),
    "LEADER_OF": ("Lãnh đạo", False, "struct"),
    "AMBASSADOR_OF": ("Đại sứ", False, "struct"),
    "MEMBER_OF": ("Thành viên", False, "struct"),
}
DIPLO = [t for t, (_, _, g) in REL.items() if g != "struct"]
# MEMBER_OF hubs (UN, WHO...) would make every path 2 hops long and meaningless
PATH_TYPES = "|".join(t for t in REL if t != "MEMBER_OF")
EDGE = ("{source: startNode(r).id, target: endNode(r).id, type: type(r), weight: r.weight, "
        "first_date: r.first_date, last_date: r.last_date, example: r.example, url: r.example_url}")
TIMEOUT = float(os.getenv("CHAT_QUERY_TIMEOUT", "15"))
# execute_read already makes the server refuse writes; this also stops procedures and file access
UNSAFE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD|FOREACH|CALL|USE|GRANT|DENY|REVOKE)\b", re.I)
HIDDEN = {"evidence", "sources", "langs", "example_url", "terms"}

_drv = None


def driver():
    global _drv
    if _drv is None:
        _drv = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:7687"),
                                    auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD")))
    return _drv


@unit_of_work(timeout=TIMEOUT)
def _work(tx, cypher: str, params: dict) -> list[dict]:
    return [r.data() for r in tx.run(cypher, params)]


def read(cypher: str, **params) -> list[dict]:
    with driver().session(default_access_mode=READ_ACCESS) as s:
        return s.execute_read(_work, cypher, params)


def run_generated(cypher: str, limit: int = 50) -> list[dict]:
    """Run LLM-written Cypher: read-only, no procedures, bounded result."""
    cypher = cypher.strip().rstrip(";")
    if ";" in cypher or UNSAFE.search(_strip_strings(cypher)):
        raise ValueError("chỉ cho phép truy vấn đọc (MATCH ... RETURN)")
    return [_slim(r) for r in read(cypher)[:limit]]


def _strip_strings(c: str) -> str:
    return re.sub(r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", "''", c)


def _slim(v):
    """Drop bulky properties (evidence JSON) from nodes / relationships returned by generated Cypher."""
    if isinstance(v, dict):
        return {k: _slim(x) for k, x in v.items() if k not in HIDDEN}
    if isinstance(v, (list, tuple)):
        return [_slim(x) for x in v]
    return v


# ---------------------------------------------------------------- retrieval
def neighborhood(ids: list[str], types: list[str], k: int = 12) -> list[dict]:
    """Strongest k edges of the given types around each seed."""
    return [row["e"] for row in read(f"""
        UNWIND $ids AS sid
        MATCH (s:Entity {{id: sid}})-[r]-(:Entity)
        WHERE type(r) IN $types
        WITH sid, r ORDER BY r.weight DESC
        WITH sid, collect(r)[..$k] AS top
        UNWIND top AS r
        RETURN DISTINCT {EDGE} AS e""", ids=ids, types=types, k=k)]


def paths(a: str, b: str, max_hops: int = 4, n: int = 3) -> list[list[dict]]:
    """Up to n shortest paths between two entities (any relation except MEMBER_OF)."""
    rows = read(f"""
        MATCH (a:Entity {{id: $a}}), (b:Entity {{id: $b}})
        MATCH p = allShortestPaths((a)-[:{PATH_TYPES}*..{max_hops}]-(b))
        RETURN [r IN relationships(p) | {EDGE}] AS edges
        LIMIT $n""", a=a, b=b, n=n)
    return [row["edges"] for row in rows]


def edges_among(ids: list[str], n: int = 80) -> list[dict]:
    return [row["e"] for row in read(f"""
        MATCH (a:Entity)-[r]->(b:Entity)
        WHERE a.id IN $ids AND b.id IN $ids
        RETURN {EDGE} AS e ORDER BY r.weight DESC LIMIT $n""", ids=ids, n=n)]


# ---------------------------------------------------------------- portrait / overview
def profile(eid: str) -> dict | None:
    rows = read("""
        MATCH (n:Entity {id: $id})
        OPTIONAL MATCH (m:Entity) WHERE m.pagerank > n.pagerank
        WITH n, count(m) + 1 AS pr_rank
        OPTIONAL MATCH (c:Entity) WHERE c.community = n.community
        RETURN n {.*, label: [l IN labels(n) WHERE l <> 'Entity'][0]} AS node, pr_rank, count(c) AS community_size""", id=eid)
    if not rows:
        return None
    out = rows[0]
    out["node"] = _slim(out["node"])
    if out["node"].get("pagerank") is None:  # app/prepare.py not run yet
        out["pr_rank"] = None
    out["relations"] = read("""
        MATCH (n:Entity {id: $id})-[r]-()
        RETURN type(r) AS type, count(*) AS edges, sum(r.weight) AS mentions,
               sum(CASE WHEN startNode(r) = n THEN 1 ELSE 0 END) AS outgoing
        ORDER BY mentions DESC""", id=eid)
    out["partners"] = read("""
        MATCH (n:Entity {id: $id})-[r]-(x:Entity)
        WHERE type(r) IN $types
        WITH x, sum(r.weight) AS mentions, collect(DISTINCT type(r)) AS types
        RETURN x.id AS id, x.name AS name, [l IN labels(x) WHERE l <> 'Entity'][0] AS label, mentions, types
        ORDER BY mentions DESC LIMIT 12""", id=eid, types=DIPLO)
    out["roles"] = read("""
        MATCH (n:Entity {id: $id})-[r:LEADER_OF|AMBASSADOR_OF|MEMBER_OF]-(x:Entity)
        RETURN type(r) AS type, x.id AS id, x.name AS name, r.title AS title,
               r.first_date AS first_date, r.last_date AS last_date
        ORDER BY r.first_date DESC LIMIT 15""", id=eid)
    out["timeline"] = read("""
        MATCH (n:Entity {id: $id})-[r]-()
        WHERE type(r) IN $types AND r.last_date >= '2016'
        RETURN substring(r.last_date, 0, 4) AS year, type(r) AS type, sum(r.weight) AS mentions
        ORDER BY year""", id=eid, types=DIPLO)
    return out


def ego(eid: str, k: int = 30) -> list[dict]:
    return [row["e"] for row in read(f"""
        MATCH (n:Entity {{id: $id}})-[r]-(:Entity)
        WHERE type(r) <> 'MEMBER_OF'
        RETURN {EDGE} AS e ORDER BY r.weight DESC LIMIT $k""", id=eid, k=k)]


def overview() -> dict:
    return {
        "nodes": read("MATCH (n:Entity) RETURN [l IN labels(n) WHERE l <> 'Entity'][0] AS label, count(*) AS n ORDER BY n DESC"),
        "edges": read("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY n DESC"),
        "top": read("""MATCH (n:Entity) WHERE n.pagerank IS NOT NULL
                       RETURN n.id AS id, n.name AS name, [l IN labels(n) WHERE l <> 'Entity'][0] AS label, n.pagerank AS pagerank,
                              coalesce(n.core_number, n.core) AS core, n.community AS community
                       ORDER BY n.pagerank DESC LIMIT 10"""),
    }
