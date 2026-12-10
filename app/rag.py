"""GraphRAG question answering with multi-hop reasoning over the Neo4j diplomatic graph.

    question
      -> entity linking (alias dictionary)                      linker.py
      -> Text2Cypher by the SLM, executed read-only (1 repair)   multi-hop query
      -> graph retrieval: k-hop neighbourhood of the entities, shortest paths between them
      -> vector retrieval: evidence sentences close to the question, mapped back to their edges
      -> SLM answer grounded in the retrieved triples, citing the news sentences [n]
"""
from __future__ import annotations

import json
import re
import sys
import time
from itertools import combinations
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import graph  # noqa: E402
import linker  # noqa: E402
import llm  # noqa: E402
from lexicon import find_triggers  # noqa: E402  (src/ is on the path via linker)

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data" / "index" / "evidence.npz"
NODES = linker.NODES
MAX_CITES = 15

SCHEMA = """Neo4j graph of diplomacy extracted from news (2016-2026).
Nodes: every node has label :Entity plus one of :Person, :Country, :Organization, :Agreement, :Event.
  properties: id (Wikidata QID like 'Q30', or 'agr:...'/'evt:...'), name (English), name_vi, description,
  pagerank, community, core_number (k-core number).
Relationships (properties: weight = number of news sentences, first_date, last_date as 'YYYY-MM-DD' strings):
  symmetric - always match WITHOUT direction, e.g. (a)-[:MET_WITH]-(b):
    MET_WITH (talks/meeting), PHONE_CALL, SIGNED_AGREEMENT, UPGRADED_PARTNERSHIP
  directed source -> target:
    VISITED (Person/Country -> Country visited), MILITARY_AID and ECONOMIC_AID (giver -> receiver),
    SANCTIONED, EXPELLED_DIPLOMAT, CONDEMNED, SUPPORTED (actor -> target),
    PARTY_TO (-> :Agreement), ATTENDED (-> :Event),
    LEADER_OF (Person -> Country/Organization; properties title, role, first_date, last_date = '' if in office),
    AMBASSADOR_OF (Person -> Country), MEMBER_OF (Country -> Organization)
An action of a country may be stored on the country node OR on its leaders. To cover both use
  (actor:Entity)-[:LEADER_OF*0..1]->(c:Country {id: '...'}) and then match the action from actor."""

FEWSHOT = """Question: Những ai đã điện đàm với Vladimir Putin?   Entities: Vladimir Putin = 'Q7747'
MATCH (p:Entity {id: 'Q7747'})-[r:PHONE_CALL]-(x:Entity)
RETURN x.name AS name, r.weight AS mentions, r.last_date AS last ORDER BY mentions DESC LIMIT 25

Question: Which countries both sanctioned Russia and gave military aid to Ukraine?   Entities: Russia = 'Q159', Ukraine = 'Q212'
MATCH (c:Country)-[s:SANCTIONED]->(:Entity {id: 'Q159'}), (c)-[m:MILITARY_AID]->(:Entity {id: 'Q212'})
RETURN c.name AS country, s.weight AS sanction_mentions, m.weight AS aid_mentions ORDER BY aid_mentions DESC LIMIT 25

Question: Lãnh đạo của những nước thành viên ASEAN đã gặp Tô Lâm là ai?   Entities: ASEAN = 'Q7768', Tô Lâm = 'Q10831196'
MATCH (c:Country)-[:MEMBER_OF]->(:Entity {id: 'Q7768'}), (p:Person)-[:LEADER_OF]->(c),
      (p)-[r:MET_WITH]-(:Entity {id: 'Q10831196'})
RETURN p.name AS leader, c.name AS country, r.weight AS mentions ORDER BY mentions DESC LIMIT 25

Question: Mỹ (kể cả lãnh đạo Mỹ) đã lên án những ai từ năm 2025?   Entities: United States = 'Q30'
MATCH (a:Entity)-[:LEADER_OF*0..1]->(:Entity {id: 'Q30'})
MATCH (a)-[r:CONDEMNED]->(t:Entity) WHERE r.last_date >= '2025'
RETURN t.name AS target, sum(r.weight) AS mentions, collect(DISTINCT a.name) AS by ORDER BY mentions DESC LIMIT 25

Question: Đường kết nối ngắn nhất giữa Tô Lâm và Volodymyr Zelenskyy?   Entities: Tô Lâm = 'Q10831196', Volodymyr Zelenskyy = 'Q3874799'
MATCH p = shortestPath((a:Entity {id: 'Q10831196'})-[*..5]-(b:Entity {id: 'Q3874799'}))
WHERE none(r IN relationships(p) WHERE type(r) = 'MEMBER_OF')
RETURN [n IN nodes(p) | n.name] AS path, [r IN relationships(p) | type(r)] AS relations

Question: Những hiệp định mà cả Israel và UAE cùng tham gia?   Entities: Israel = 'Q801', United Arab Emirates = 'Q878'
MATCH (:Entity {id: 'Q801'})-[:PARTY_TO]->(g:Agreement)<-[:PARTY_TO]-(:Entity {id: 'Q878'})
RETURN g.name AS agreement, g.first_date AS first_seen LIMIT 25"""

CYPHER_SYSTEM = f"""You translate questions about international diplomacy into ONE read-only Neo4j Cypher query.
{SCHEMA}

Rules:
- Identify entities by the ids given in "Entities" ({{id: '...'}}). Only for an entity missing from that list,
  match its English name: (x:Entity {{name: 'Russia'}}).
- Only MATCH / OPTIONAL MATCH / WITH / WHERE / RETURN / ORDER BY / LIMIT. No CALL, no writes, no APOC.
- Return names (x.name), not whole nodes. Always end with LIMIT 25 or less.
- Use as many hops as the question needs (multi-hop).
- Output only the query inside ```cypher ... ```, no explanation.

Examples:
{FEWSHOT}"""

ANSWER_SYSTEM = """Bạn là trợ lý phân tích mạng lưới ngoại giao giữa các nguyên thủ quốc gia, quốc gia và tổ chức quốc tế.
Trả lời CHỈ dựa trên DỮ LIỆU được cung cấp (kết quả truy vấn đồ thị, các quan hệ, câu bằng chứng từ báo chí).
- Trả lời bằng ngôn ngữ của câu hỏi (tiếng Việt nếu câu hỏi là tiếng Việt). Ngắn gọn, đi thẳng vào ý chính, dùng gạch đầu dòng khi liệt kê.
- Với câu hỏi nhiều bước, nêu ngắn gọn chuỗi suy luận qua các nút (A → B → C).
- Trích dẫn bằng chứng bằng số trong ngoặc vuông, ví dụ [2], ngay sau ý được câu đó hỗ trợ.
- "weight"/"mentions" là số câu báo nhắc đến quan hệ, không phải số lần sự kiện xảy ra.
- Nếu dữ liệu không đủ để trả lời, nói rõ là đồ thị chưa có thông tin đó. Không bịa thêm."""


def answer(question: str, history: list[dict] | None = None) -> dict:
    t0, timing = time.time(), {}
    history = (history or [])[-4:]
    ents = linker.link(question)
    if not ents:  # follow-up question ("còn Pháp thì sao?" links, "họ đã ký gì?" does not)
        for h in reversed(history):
            if h.get("entities"):
                ents = h["entities"]
                break
    ids = [e["id"] for e in ents][:4]
    lang = "vi" if any(ord(c) > 0x7F for c in question) else "en"
    types = find_triggers(linker.pp.vn_norm(question), lang)
    timing["link"] = _lap(t0)

    # 1. Text2Cypher (multi-hop), with one self-repair round
    cypher, rows, error = _text2cypher(question, ents, history)
    timing["cypher"] = _lap(t0)

    # 2. graph retrieval
    edges = []
    for a, b in list(combinations(ids, 2))[:3]:
        for p in graph.paths(a, b):
            edges += p
    hood_types = (types + ["LEADER_OF"]) if types else list(graph.REL)
    if ids:
        edges += graph.neighborhood(ids, [t for t in hood_types if t != "MEMBER_OF"], k=12)
    # 3. vector retrieval -> edges
    hits = _vector_hits(question)
    timing["retrieve"] = _lap(t0)

    cites, triples = _context(edges, hits)
    prompt = _answer_prompt(question, history, ents, cypher, rows, error, triples, cites)
    text = llm.chat(ANSWER_SYSTEM, prompt, temperature=0.2)
    timing["answer"] = _lap(t0)

    # nodes for the reasoning graph: entities, path/neighbourhood nodes, names in the query result
    viz = list(dict.fromkeys(ids + _ids_in_rows(rows) + [x for e in edges[:40] for x in (e["source"], e["target"])]))[:45]
    used = {int(n) for n in re.findall(r"\[(\d+)\]", text)}
    return {
        "answer": text, "entities": ents, "relation_hints": types,
        "cypher": cypher, "rows": rows[:25], "cypher_error": error,
        "citations": [dict(c, n=i + 1, used=(i + 1) in used) for i, c in enumerate(cites)],
        "graph": subgraph(viz, extra=edges, focus=ids),
        "timing": timing, "model": llm.MODEL,
    }


def subgraph(ids: list[str], extra: list[dict] = (), focus: list[str] = ()) -> dict:
    ids = [i for i in ids if i in NODES]
    seen, edges = set(), []
    # shortcut: caps keep the drawing readable; raise them for a bigger reasoning graph
    for e in list(extra)[:45] + (graph.edges_among(ids, n=30) if ids else []):
        k = (e["source"], e["target"], e["type"])
        if k not in seen and e["source"] in NODES and e["target"] in NODES:
            seen.add(k)
            edges.append(e)
    node_ids = list(dict.fromkeys(ids + [x for e in edges for x in (e["source"], e["target"])]))
    nodes = [{"id": i, "name": NODES[i]["name"], "name_vi": NODES[i].get("name_vi"), "label": NODES[i]["label"],
              "degree": NODES[i].get("degree", 0), "focus": i in focus} for i in node_ids]
    return {"nodes": nodes, "edges": [{k: e.get(k) for k in ("source", "target", "type", "weight", "first_date",
                                                              "last_date", "example", "url")} for e in edges]}


# ---------------------------------------------------------------- steps
def _text2cypher(question: str, ents: list[dict], history: list[dict]) -> tuple[str, list, str | None]:
    ent_txt = ", ".join(f"{e['name']} ({e['label']}) = '{e['id']}'" for e in ents) or "(none found)"
    prev = "".join(f"Previous question: {h['question']}\n" for h in history if h.get("question"))
    user = f"{prev}Question: {question}\nEntities: {ent_txt}"
    cypher, error = "", None
    for _ in range(2):
        out = llm.chat(CYPHER_SYSTEM, user)
        m = re.search(r"```(?:cypher)?\s*(.*?)```", out, re.S)
        cypher = (m.group(1) if m else out).strip()
        try:
            return cypher, graph.run_generated(cypher), None
        except Exception as e:  # noqa: BLE001  (syntax / unsafe / timeout -> one repair round)
            error = str(getattr(e, "message", None) or e)[:400]
            user += f"\n\nYour query:\n{cypher}\nfailed with: {error}\nFix it and output only the corrected query."
    return cypher, [], error


_index = None


def _vector_hits(question: str, k: int = 6) -> list[dict]:
    global _index
    if _index is None:
        if not INDEX.exists():
            _index = False
        else:
            z = np.load(INDEX)
            _index = (z["vectors"].astype(np.float32), json.loads(str(z["meta"])), z["texts"])
    if not _index:
        return []
    vecs, meta, _ = _index
    sims = vecs @ llm.embed([question])[0]
    best = set(np.argsort(-sims)[:k].tolist())
    return [dict(m, score=float(sims[m["row"]])) for m in meta if m["row"] in best]


def _context(edges: list[dict], hits: list[dict]) -> tuple[list[dict], list[str]]:
    cites, by_sentence, triples, seen = [], {}, [], set()

    def cite(sentence, url, date):
        if sentence and sentence not in by_sentence and len(cites) < MAX_CITES:
            by_sentence[sentence] = len(cites) + 1
            cites.append({"sentence": sentence, "url": url, "date": date})
        return by_sentence.get(sentence)

    for e in edges:
        k = (e["source"], e["target"], e["type"])
        if k in seen:
            continue
        seen.add(k)
        n = cite(e.get("example"), e.get("url"), e.get("last_date"))
        triples.append(_triple(e) + (f" [{n}]" if n else ""))
    for h in hits:
        n = cite(h["sentence"], h["url"], h["date"])
        k = (h["source"], h["target"], h["type"])
        if k not in seen:
            seen.add(k)
            triples.append(_triple(h) + (f" [{n}]" if n else ""))
    return cites, triples[:40]


def _triple(e: dict) -> str:
    a, b = NODES.get(e["source"], {}).get("name", e["source"]), NODES.get(e["target"], {}).get("name", e["target"])
    arrow = "-" if graph.REL.get(e["type"], ("", True))[1] else "->"
    w = f", weight={e['weight']}" if e.get("weight") else ""
    span = f", {e.get('first_date') or '?'}..{e.get('last_date') or 'nay'}" if e.get("first_date") else ""
    return f"({a}) -[{e['type']}{w}{span}]{arrow} ({b})"


def _answer_prompt(question, history, ents, cypher, rows, error, triples, cites) -> str:
    parts = []
    if history:
        parts.append("HỘI THOẠI TRƯỚC:\n" + "\n".join(
            f"Hỏi: {h['question']}\nĐáp: {(h.get('answer') or '')[:400]}" for h in history))
    parts.append("THỰC THỂ NHẬN DẠNG: " + (", ".join(f"{e['name']} ({e['label']})" for e in ents) or "không có"))
    if cypher:
        res = json.dumps(rows[:25], ensure_ascii=False, default=str)[:2500] if rows else (
            f"lỗi: {error}" if error else "không có kết quả")
        parts.append(f"TRUY VẤN ĐỒ THỊ (Cypher):\n{cypher}\nKẾT QUẢ: {res}")
    parts.append("CÁC QUAN HỆ LIÊN QUAN TRONG ĐỒ THỊ:\n" + ("\n".join(triples) or "không có"))
    parts.append("CÂU BẰNG CHỨNG:\n" + ("\n".join(f"[{i + 1}] ({c['date']}) {c['sentence']}"
                                                   for i, c in enumerate(cites)) or "không có"))
    parts.append(f"CÂU HỎI: {question}")
    return "\n\n".join(parts)


_name_index = None


def _ids_in_rows(rows: list[dict]) -> list[str]:
    global _name_index
    if _name_index is None:
        _name_index = {}
        for i, n in NODES.items():
            for k in (n["name"], n.get("name_vi")):
                if k:
                    _name_index.setdefault(k, i)
    out = []

    def walk(v):
        if isinstance(v, str) and v in _name_index:
            out.append(_name_index[v])
        elif isinstance(v, dict):
            if v.get("id") in NODES:
                out.append(v["id"])
            else:
                for x in v.values():
                    walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
    walk(rows)
    return list(dict.fromkeys(out))


def _lap(t0: float) -> float:
    return round(time.time() - t0, 2)


if __name__ == "__main__":
    print(json.dumps(answer(" ".join(sys.argv[1:]) or "Những nước nào vừa trừng phạt Nga vừa viện trợ quân sự cho Ukraine?"),
                     ensure_ascii=False, indent=1, default=str))
