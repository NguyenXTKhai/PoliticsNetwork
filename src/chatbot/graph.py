"""Runs a query plan on Neo4j, one Cypher query per hop, and returns answers with the paths that prove them.

Countries act through people: "which countries condemned X" must also count a foreign minister who did. An action of a
person is therefore credited to the country / organization the person led (LEADER_OF) on the date of the news sentence.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field

from dotenv import load_dotenv
from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable

from .linker import Linker, fix_tones, strip_tones
from .plan import CONTACT, DIPLOMATIC, STRUCTURAL, SYMMETRIC, Hop, Plan

load_dotenv()
MAX_FRONTIER = 400   # nodes carried to the next hop, strongest first
DATED = DIPLOMATIC + ["PARTY_TO", "ATTENDED"]
SINGLE_OFFICE = {"head_of_state", "head_of_government", "foreign_minister", "defence_minister", "org_head"}

# is date d inside one of the terms "start/end"? (terms without a start date are ignored)
_IN_TERM = "any(t IN {terms} WHERE split(t,'/')[0] <> '' AND split(t,'/')[0] <= d AND (split(t,'/')[1] = '' OR d <= split(t,'/')[1]))"
_RANGE = "($from = '' OR d >= $from) AND ($to = '' OR d <= $to)"

VERB = {"MET_WITH": "gặp, hội đàm với", "PHONE_CALL": "điện đàm với", "VISITED": "thăm", "SIGNED_AGREEMENT": "ký kết với",
        "UPGRADED_PARTNERSHIP": "nâng cấp quan hệ với", "MILITARY_AID": "viện trợ quân sự cho",
        "ECONOMIC_AID": "viện trợ kinh tế, nhân đạo cho", "SANCTIONED": "trừng phạt",
        "EXPELLED_DIPLOMAT": "trục xuất hoặc triệu hồi nhà ngoại giao với", "CONDEMNED": "lên án, chỉ trích",
        "SUPPORTED": "ủng hộ", "LEADER_OF": "giữ chức vụ tại", "AMBASSADOR_OF": "là đại sứ tại",
        "MEMBER_OF": "là thành viên của", "PARTY_TO": "là một bên của", "ATTENDED": "tham dự"}


def in_terms(d: str, terms: list[str]) -> bool:
    return any(a and a <= d and (not b or d <= b) for a, b in (t.split("/") for t in terms))


@dataclass
class Row:
    """One matched relation: src (frontier node) ... a -[rel]- b ... dst (answer node)."""
    src: str
    a: str
    b: str
    dst: str
    rel: str       # Neo4j element id
    type: str
    s: str         # stored start / end node of the relation
    t: str
    dates: list[str]
    n: int
    title: str = ""
    terms: list[str] = field(default_factory=list)


@dataclass
class Result:
    answers: list[dict] = field(default_factory=list)   # {id, score, paths: [[Row, ...], ...]}
    rows: list[Row] = field(default_factory=list)       # for between: all relations
    cypher: list[dict] = field(default_factory=list)    # {title, query, params, rows}
    table: list[dict] = field(default_factory=list)     # rank / profile / community data
    notes: list[str] = field(default_factory=list)


class Graph:
    def __init__(self, linker: Linker) -> None:
        self.lk = linker
        self.drv = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:7687"),
                                        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD")),
                                        notifications_min_severity="OFF")
        self.wait()

    def wait(self, seconds: int = 180) -> None:
        """Neo4j opens its port 1-2 minutes before it answers queries after "docker compose up"."""
        end, told = time.time() + seconds, False
        while True:
            try:
                return self.drv.verify_connectivity()
            except ServiceUnavailable:
                if time.time() > end:
                    raise SystemExit("Không kết nối được Neo4j. Chạy: docker compose up -d, rồi xem: docker logs neo4j-diplomacy") from None
                if not told:
                    print("Đang đợi Neo4j khởi động (có thể mất 1-2 phút) ...", file=sys.stderr, flush=True)
                    told = True
                time.sleep(3)

    def run(self, res: Result, title: str, query: str, **params) -> list[dict]:
        with self.drv.session(default_access_mode="READ") as s:
            rows = s.run(query, **params).data()
        shown = {k: (v if not isinstance(v, list) or len(v) <= 8 else v[:8] + [f"... ({len(v)})"]) for k, v in params.items()}
        res.cypher.append({"title": title, "query": query, "params": shown, "rows": len(rows)})
        return rows

    # ------------------------------------------------------------ one hop
    def hop(self, res: Result, ids: list[str], h: Hop, dfrom: str, dto: str, last: bool, title: str) -> list[Row]:
        rows: list[Row] = []
        if dated := [r for r in h.rels if r in DATED]:
            rows += self._dated(res, ids, dated, h, dfrom, dto, title)
        if struct := [r for r in h.rels if r not in DATED]:
            rows += self._struct(res, ids, struct, h, dfrom, dto, last, title)
        best: dict[tuple, Row] = {}
        for r in rows:  # several offices of one person give the same relation more than once
            k = (r.src, r.dst, r.rel)
            if r.src != r.dst and (k not in best or r.n > best[k].n):
                best[k] = r
        return sorted(best.values(), key=lambda r: (-r.n, r.src, r.dst, r.rel))

    def _dated(self, res, ids, rels, h, dfrom, dto, title) -> list[Row]:
        left, right = {"out": ("-", "->"), "in": ("<-", "-"), "any": ("-", "-")}[h.dir]
        q = f"""MATCH (c:Entity) WHERE c.id IN $ids
CALL (c) {{
  RETURN c AS a, NULL AS terms
  UNION ALL
  MATCH (a:Person)-[l:LEADER_OF]->(c) RETURN a, l.terms AS terms
}}
MATCH (a){left}[r:{'|'.join(rels)}]{right}(b)
WITH c, a, r, b, [d IN r.dates WHERE {_RANGE} AND (terms IS NULL OR {_IN_TERM.format(terms='terms')})] AS ds
WHERE size(ds) > 0
CALL (b, ds) {{
  WITH b, ds WHERE $label = 'Any' OR $label IN labels(b)
  RETURN b AS x, ds AS xs
  UNION ALL
  MATCH (b:Person)-[l:LEADER_OF]->(x:Entity) WHERE $label IN ['Country', 'Organization'] AND $label IN labels(x)
  RETURN x, [d IN ds WHERE {_IN_TERM.format(terms='l.terms')}] AS xs
}}
WITH c, a, r, b, x, xs WHERE size(xs) > 0
RETURN c.id AS src, a.id AS a, b.id AS b, x.id AS dst, elementId(r) AS rel, type(r) AS type,
       startNode(r).id AS s, endNode(r).id AS t, xs AS dates"""
        rows = self.run(res, title, q, ids=ids, label=h.to, **{"from": dfrom, "to": dto})
        return [Row(**r, n=len(r["dates"])) for r in rows]

    def _struct(self, res, ids, rels, h, dfrom, dto, last, title) -> list[Row]:
        left, right = {"out": ("-", "->"), "in": ("<-", "-"), "any": ("-", "-")}[h.dir]
        # no date in the question: current holders if the holders are the answer, else anyone in office in the news period
        lo = dfrom or (self.lk.today if last and not dto else "2016-01-01")
        hi = dto or self.lk.today
        q = f"""MATCH (c:Entity){left}[r:{'|'.join(rels)}]{right}(x:Entity)
WHERE c.id IN $ids AND ($label = 'Any' OR $label IN labels(x))
  AND (r.terms IS NULL OR (($role = '' OR $role IN split(r.role, '|')) AND any(t IN r.terms
       WHERE split(t,'/')[0] <> '' AND split(t,'/')[0] <= $to AND (split(t,'/')[1] = '' OR split(t,'/')[1] >= $from))))
RETURN c.id AS src, c.id AS a, x.id AS b, x.id AS dst, elementId(r) AS rel, type(r) AS type, startNode(r).id AS s,
       endNode(r).id AS t, coalesce(r.title, '') AS title, coalesce(r.terms, []) AS terms, coalesce(r.role, '') AS role"""
        rows = self.run(res, title, q, ids=ids, label=h.to, role=h.role, **{"from": lo, "to": hi})
        if last and lo == self.lk.today:  # Wikidata leaves old terms open: one holder per office, the latest
            newest: dict[tuple, str] = {}
            start = lambda r: max((t.split("/")[0] for t in r["terms"] if t.endswith("/")), default="")  # noqa: E731
            for r in rows:
                for role in set(r["role"].split("|")) & SINGLE_OFFICE:
                    newest[r["t"], role] = max(newest.get((r["t"], role), ""), start(r))
            rows = [r for r in rows if not (rs := set(r["role"].split("|")) & SINGLE_OFFICE)
                    or any(newest[r["t"], x] == start(r) for x in rs)]
        return [Row(**{k: v for k, v in r.items() if k != "role"}, dates=[], n=1) for r in rows]

    # ------------------------------------------------------------ plans
    def execute(self, plan: Plan, ents: list[str], dfrom: str, dto: str) -> Result:
        """ents[i] is the node id of entity E(i+1)."""
        res = Result()
        node = lambda e: ents[int(e[1:]) - 1]  # noqa: E731
        if plan.intent == "find":
            self._find(res, plan, node, dfrom, dto)
        elif plan.intent == "path":
            self._path(res, *map(node, plan.entities), dfrom, dto)
        elif plan.intent == "between":
            self._between(res, *map(node, plan.entities), dfrom, dto)
        elif plan.intent == "profile":
            self._profile(res, node(plan.entities[0]), dfrom, dto)
        elif plan.intent == "rank":
            self._rank(res, plan, dfrom, dto)
        elif plan.intent == "community":
            self._community(res, node(plan.entities[0]))
        return res

    def _chain(self, res, chain, node, dfrom, dto, no: int) -> dict[str, dict]:
        """-> {answer id: {score, paths}}; a path has one Row per hop."""
        start = node(chain.start)
        front: dict[str, list[Row]] = {start: []}  # node -> strongest path that reaches it
        office: dict[str, list[str]] = {}          # person reached through an office -> terms of that office
        for i, h in enumerate(chain.hops, 1):
            last = i == len(chain.hops)
            rows = self.hop(res, list(front), h, dfrom, dto, last, f"Nhánh {no}, bước {i}: {' / '.join(h.rels)} -> {h.to}")
            by = defaultdict(list)
            for r in rows:
                if r.dates and r.src in office:  # "prime ministers who met ...": only what they did while in office
                    r.dates = [d for d in r.dates if in_terms(d, office[r.src])]
                    r.n = len(r.dates)
                    if not r.n:
                        continue
                # no walking back along the relation just used, and never back to the start
                if r.dst != start and (not front[r.src] or front[r.src][-1].rel != r.rel):
                    by[r.dst].append(r)
            if last:
                out = {}
                for q, rs in by.items():
                    paths = sorted((front[r.src] + [r] for r in rs), key=lambda p: (-min(x.n for x in p), -p[-1].n))
                    out[q] = {"score": sum({r.rel: r.n for r in rs}.values()), "paths": paths, "via": len({r.src for r in rs})}
                return out
            office = {q: [t for r in rs for t in r.terms] for q, rs in by.items() if all(r.type == "LEADER_OF" for r in rs)}
            ranked = sorted(by.items(), key=lambda kv: (-sum(r.n for r in kv[1]), kv[0]))
            if len(ranked) > MAX_FRONTIER:
                res.notes.append(f"Bước {i} có {len(ranked)} nút trung gian, chỉ đi tiếp từ {MAX_FRONTIER} nút mạnh nhất.")
            front = {q: front[rs[0].src] + [max(rs, key=lambda r: r.n)] for q, rs in ranked[:MAX_FRONTIER]}
            if not front:
                return {}
        return {}

    def _find(self, res, plan, node, dfrom, dto) -> None:
        sets = [self._chain(res, c, node, dfrom, dto, i) for i, c in enumerate(plan.chains, 1)]
        starts = {node(c.start) for c in plan.chains}
        if plan.combine == "or":
            keys = set().union(*sets)
        else:
            keys = set.intersection(*(set(s) for s, c in zip(sets, plan.chains) if not c.neg))
            keys -= set().union(*(s for s, c in zip(sets, plan.chains) if c.neg))
        used = [s for s, c in zip(sets, plan.chains) if not c.neg]
        for q in keys - starts:
            hit = [s[q] for s in used if q in s]
            # every condition must be well supported, so the weakest one decides the order
            res.answers.append({"id": q, "score": min(h["score"] for h in hit), "via": max(h["via"] for h in hit),
                                "paths": [h["paths"][0] for h in hit]})
        res.answers.sort(key=lambda a: (-a["score"], -self.lk.rank.get(a["id"], 0), a["id"]))

    def _path(self, res, x, y, dfrom, dto) -> None:
        for rels in (CONTACT, DIPLOMATIC):
            q = f"""MATCH (a:Entity {{id: $a}}), (b:Entity {{id: $b}})
MATCH p = allShortestPaths((a)-[:{'|'.join(rels)}*..6]-(b))
WHERE all(r IN relationships(p) WHERE any(d IN r.dates WHERE {_RANGE}))
WITH p, reduce(m = 1000000, r IN relationships(p) | CASE WHEN r.weight < m THEN r.weight ELSE m END) AS strength
ORDER BY strength DESC
WITH [n IN nodes(p) | n.id] AS ids, collect(p)[0] AS p, max(strength) AS strength
ORDER BY strength DESC LIMIT 5
RETURN [n IN nodes(p) | n.id] AS nodes, [r IN relationships(p) | {{rel: elementId(r), type: type(r), s: startNode(r).id,
       t: endNode(r).id, dates: [d IN r.dates WHERE {_RANGE}]}}] AS rels"""
            rows = self.run(res, "Đường đi ngắn nhất qua " + " / ".join(rels), q, a=x, b=y, **{"from": dfrom, "to": dto})
            if rows:
                break
        if rows and len(rows[0]["nodes"]) == 2:
            res.notes.append("Hai thực thể có quan hệ trực tiếp; kèm theo các trung gian chung mạnh nhất.")
            q = f"""MATCH (a:Entity {{id: $a}})-[r:{'|'.join(rels)}]-(m:Entity)-[q:{'|'.join(rels)}]-(b:Entity {{id: $b}})
WITH m, [d IN r.dates WHERE {_RANGE}] AS x, [d IN q.dates WHERE {_RANGE}] AS y, r, q WHERE m.id <> $a AND m.id <> $b AND size(x) > 0 AND size(y) > 0
ORDER BY size(x) + size(y) DESC
WITH m, collect({{x: x, y: y, r: r, q: q}})[0] AS e ORDER BY CASE WHEN size(e.x) < size(e.y) THEN size(e.x) ELSE size(e.y) END DESC, m.pagerank DESC LIMIT 5
RETURN [$a, m.id, $b] AS nodes, [{{rel: elementId(e.r), type: type(e.r), s: startNode(e.r).id, t: endNode(e.r).id, dates: e.x}},
       {{rel: elementId(e.q), type: type(e.q), s: startNode(e.q).id, t: endNode(e.q).id, dates: e.y}}] AS rels"""
            rows = rows[:1] + self.run(res, "Trung gian chung", q, a=x, b=y, **{"from": dfrom, "to": dto})
        for r in rows:
            ns = r["nodes"]
            path = [Row(src=ns[i], a=ns[i], b=ns[i + 1], dst=ns[i + 1], n=len(e["dates"]), **e) for i, e in enumerate(r["rels"])]
            res.answers.append({"id": "|".join(ns), "nodes": ns, "score": min(p.n for p in path), "paths": [path]})

    def _between(self, res, x, y, dfrom, dto) -> None:
        label = self.lk.nodes[y]["label"]
        rows = self.hop(res, [x], Hop(rels=DATED if label in ("Agreement", "Event") else DIPLOMATIC, dir="any", to=label),
                        dfrom, dto, True, "Mọi hành động ngoại giao giữa hai bên")
        rows += self.hop(res, [x], Hop(rels=["LEADER_OF", "AMBASSADOR_OF", "MEMBER_OF"], dir="any", to=label),
                         dfrom or "2016-01-01", dto, False, "Quan hệ chức vụ, thành viên")
        res.rows = [r for r in rows if r.dst == y]
        if not res.rows:
            self._path(res, x, y, dfrom, dto)
            res.notes.append("Không có quan hệ trực tiếp trong dữ liệu; dưới đây là đường kết nối gián tiếp.")

    def _profile(self, res, x, dfrom, dto) -> None:
        q = """MATCH (n:Entity {id: $id}) OPTIONAL MATCH (n)-[r]-() WITH n, type(r) AS type, count(r) AS edges, sum(r.weight) AS mentions
ORDER BY mentions DESC
RETURN properties(n) AS props, collect({type: type, edges: edges, mentions: mentions}) AS relations"""
        res.table = self.run(res, "Thuộc tính, chỉ số mạng và số quan hệ theo loại", q, id=x)
        rows = self.hop(res, [x], Hop(rels=["LEADER_OF", "AMBASSADOR_OF"], dir="out" if self.lk.nodes[x]["label"] == "Person" else "in"),
                        dfrom, dto, self.lk.nodes[x]["label"] != "Person", "Chức vụ")
        if self.lk.nodes[x]["label"] != "Person":
            top = self.hop(res, [x], Hop(rels=["LEADER_OF"], dir="in", to="Person", role="head_of_state"), dfrom, dto, True, "Nguyên thủ")
            gov = self.hop(res, [x], Hop(rels=["LEADER_OF"], dir="in", to="Person", role="head_of_government"), dfrom, dto, True, "Người đứng đầu chính phủ")
            org = self.hop(res, [x], Hop(rels=["LEADER_OF"], dir="in", to="Person", role="org_head"), dfrom, dto, True, "Người đứng đầu tổ chức")
            rows = list({r.rel: r for r in top + gov + org}.values())
        else:
            rows.sort(key=lambda r: max(r.terms or [""]), reverse=True)
        acts = self.hop(res, [x], Hop(rels=DATED, dir="any"), dfrom, dto, True, "Đối tác và hành động nổi bật")
        res.rows = rows[:4] + acts[:10]

    def _rank(self, res, plan, dfrom, dto) -> None:
        if plan.metric != "relation":
            q = f"""MATCH (n:Entity) WHERE n.{plan.metric if plan.metric != 'degree' else 'diplo_degree'} IS NOT NULL AND ($label = 'Any' OR $label IN labels(n))
RETURN n.id AS id, n.{plan.metric if plan.metric != 'degree' else 'diplo_degree'} AS value, n.{plan.metric}_rank AS rank, n.community AS community
ORDER BY value DESC, id LIMIT 10"""
            res.table = self.run(res, f"Xếp hạng theo {plan.metric}", q, label=plan.label)
            if dfrom or dto:
                res.notes.append("Chỉ số mạng tính trên toàn bộ thời gian, không lọc theo năm trong câu hỏi.")
            return
        rels = [r for r in plan.rank_rels if r in DATED]
        if not rels:
            res.notes.append("Không xếp hạng được theo quan hệ chức vụ hoặc thành viên.")
            return
        # an action counts for the node itself and, for countries / organizations, for those who led it at the time
        own = {"out": "startNode(r)", "in": "endNode(r)"}.get(plan.rank_dir)
        pick = f"UNWIND [{own}] AS b" if own else "UNWIND [startNode(r), endNode(r)] AS b"
        q = f"""MATCH ()-[r:{'|'.join(rels)}]->()
WITH r, [d IN r.dates WHERE {_RANGE}] AS ds WHERE size(ds) > 0
{pick}
CALL (b, ds) {{
  WITH b, ds WHERE $label = 'Any' OR $label IN labels(b)
  RETURN b AS x, ds AS xs
  UNION ALL
  MATCH (b:Person)-[l:LEADER_OF]->(x:Entity) WHERE $label IN ['Country', 'Organization'] AND $label IN labels(x)
  RETURN x, [d IN ds WHERE {_IN_TERM.format(terms='l.terms')}] AS xs
}}
WITH x, r, max(size(xs)) AS n WHERE n > 0
RETURN x.id AS id, sum(n) AS value, count(r) AS edges ORDER BY value DESC, id LIMIT 10"""
        res.table = self.run(res, "Xếp hạng theo số câu tin: " + " / ".join(rels), q, label=plan.label, **{"from": dfrom, "to": dto})
        for x in res.table[:3]:
            rows = self.hop(res, [x["id"]], Hop(rels=rels, dir=plan.rank_dir), dfrom, dto, True, f"Bằng chứng cho {self.lk.name(x['id'])}")
            res.rows += rows[:3]

    def _community(self, res, x) -> None:
        q = """MATCH (n:Entity {id: $id}) MATCH (m:Entity {community: n.community})
WITH n.community AS community, m ORDER BY m.pagerank IS NULL, m.pagerank DESC, m.id
RETURN community, count(m) AS size, collect(m.id)[..15] AS top"""
        res.table = self.run(res, "Cộng đồng Louvain của thực thể", q, id=x)
        top = res.table[0]["top"] if res.table else []
        q = f"""MATCH (a:Entity)-[r:{'|'.join(DIPLOMATIC)}]->(b:Entity) WHERE a.id IN $ids AND b.id IN $ids
RETURN a.id AS src, a.id AS a, b.id AS b, b.id AS dst, elementId(r) AS rel, type(r) AS type, a.id AS s, b.id AS t, r.dates AS dates
ORDER BY r.weight DESC, rel LIMIT 8"""
        res.rows = [Row(**r, n=len(r["dates"])) for r in
                    self.run(res, "Quan hệ mạnh nhất giữa các nút trung tâm của cộng đồng", q, ids=list(dict.fromkeys(top + [x])))]

    # ------------------------------------------------------------ evidence
    def evidence(self, rows: list[Row], k: int = 2) -> dict[str, list[dict]]:
        """Best k sentences (then newest) per relation, restricted to the dates the row was matched on."""
        with self.drv.session(default_access_mode="READ") as s:
            data = s.run("UNWIND $ids AS i MATCH ()-[r]->() WHERE elementId(r) = i RETURN i, r.evidence AS e",
                         ids=list({r.rel for r in rows})).data()
        ev = {d["i"]: json.loads(d["e"]) if d["e"] else [] for d in data}
        out = {}
        for r in rows:
            ok = [x for x in ev.get(r.rel, []) if x["date"] in set(r.dates)]
            # a sentence that names both sides and is not a long live-blog paragraph is the most convincing one
            keys = [{strip_tones(w) for w in (self.lk.name(q).split()[-1], self.lk.nodes[q]["name"].split()[-1])} for q in (r.s, r.t)]
            good = lambda x: (sum(any(w in strip_tones(x["sentence"]) for w in ks) for ks in keys), len(x["sentence"]) < 300, x["date"])  # noqa: E731
            out[r.rel] = [x | {"sentence": fix_tones(x["sentence"])} for x in sorted(ok, key=good, reverse=True)[:k]]
        return out

    def fact(self, r: Row) -> str:
        nm = self.lk.name
        txt = f"{nm(r.s)} {VERB[r.type]} {nm(r.t)}"
        if r.type in ("LEADER_OF", "AMBASSADOR_OF"):
            terms = "; ".join(f"{t.split('/')[0] or '?'} đến {t.split('/')[1] or 'nay'}" for t in r.terms[-3:])
            return f"{txt} ({r.title}; {terms})"
        if r.type in STRUCTURAL and not r.dates:
            return txt
        span = r.dates[0] if r.dates[0] == r.dates[-1] else f"{r.dates[0]} đến {r.dates[-1]}"
        for own, side in ((r.a, r.src), (r.b, r.dst)):
            if own != side:
                txt += f", khi {nm(own)} đang giữ chức tại {nm(side)}"
        return f"{txt} ({r.n} câu tin, {span})"


__all__ = ["Graph", "Result", "Row", "SYMMETRIC", "VERB"]
