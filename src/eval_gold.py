"""Step 9b - Gold ANSWERS for an end-to-end test of the chatbot, computed without the chatbot.

eval_chatbot.py compares the chatbot's plan with a hand-written gold plan, both run by the same engine on the same
graph, so an error in the engine or in the graph itself cannot show up there. Here every gold answer is computed
directly from data/graph/edges.json in plain Python (no Neo4j, no chatbot code), and eval_chatbot.py --gold-answers
checks the answers the chatbot actually returns against them.

Semantics, chosen to match what a reader expects:
  * an action counts when it is stored on the node itself (strict); the chatbot may also credit a leader's action to
    the country, so the chatbot's answer set can be larger: the score is the recall of the strongest gold answers;
  * "leaders of X" = persons whose LEADER_OF term covers the date of the news sentence (as in the chatbot);
  * "since 2025" = at least one news sentence dated 2025 or later;
  * paths: shortest paths over MET_WITH / PHONE_CALL / VISITED / SIGNED_AGREEMENT, as in the chatbot.

Usage:
    python src/eval_gold.py        # -> data/eval/chatbot_gold_answers.jsonl (re-run after build_graph.py)
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "data" / "graph"
OUT = ROOT / "data" / "eval" / "chatbot_gold_answers.jsonl"
CONTACT = ["MET_WITH", "PHONE_CALL", "VISITED", "SIGNED_AGREEMENT"]
TOP = 5

NODES = {n["id"]: n for n in json.loads((GRAPH / "nodes.json").read_text(encoding="utf-8"))}
EDGES = json.loads((GRAPH / "edges.json").read_text(encoding="utf-8"))
ID = {}
for q, n in sorted(NODES.items()):
    ID.setdefault(n["name"], q)
BY_NODE = defaultdict(list)
for e in EDGES:
    e["dates"] = sorted(x["date"] for x in e.get("evidence") or [] if x.get("date"))
    BY_NODE[e["source"]].append(e)
    BY_NODE[e["target"]].append(e)


def nid(name: str) -> str:
    return ID[name]


def acts(x: str, typ: str, direction: str = "any", label: str | None = None, since: str = "",
         dated: bool = True) -> dict[str, list[str]]:
    """Neighbours of x over `typ` -> news dates (structural edges: [''] so they still count)."""
    out: dict[str, list[str]] = defaultdict(list)
    for e in BY_NODE[x]:
        if e["type"] != typ or (direction == "out" and e["source"] != x) or (direction == "in" and e["target"] != x):
            continue
        other = e["target"] if e["source"] == x else e["source"]
        if other == x or (label and NODES[other]["label"] != label):
            continue
        ds = [d for d in e["dates"] if d >= since] if dated else [""]
        if ds:
            out[other] += ds
    return dict(out)


def members(org: str) -> set[str]:
    return set(acts(nid(org), "MEMBER_OF", "in", dated=False))


def terms(person: str, place: str) -> list[tuple[str, str]]:
    out = []
    for e in BY_NODE[person]:
        if e["type"] == "LEADER_OF" and e["source"] == person and e["target"] == place:
            for t in e.get("terms") or []:
                a, b = t.split("/")
                if a:
                    out.append((a, b))
    return out


def leaders_acting(places: set[str], other: str, typ: str) -> dict[str, list[str]]:
    """Persons who did `typ` with `other` while leading one of `places`."""
    out = {}
    for p, ds in acts(nid(other) if other in ID else other, typ, label="Person").items():
        ts = [t for c in places for t in terms(p, c)]
        ok = [d for d in ds if any(a <= d and (not b or d <= b) for a, b in ts)]
        if ok:
            out[p] = ok
    return out


def top(d: dict[str, list[str]], k: int = TOP) -> list[str]:
    return [q for q, _ in sorted(d.items(), key=lambda kv: (-len(kv[1]), kv[0]))][:k]


def both(a: dict, b: dict) -> dict:
    """Answers in both sets; the weaker condition decides the order (as in the chatbot)."""
    return {q: a[q] if len(a[q]) <= len(b[q]) else b[q] for q in a.keys() & b.keys()}


def contact_paths(a: str, b: str) -> tuple[int, list[str]]:
    g = nx.Graph()
    g.add_edges_from((e["source"], e["target"]) for e in EDGES if e["type"] in CONTACT and e["dates"])
    ps = list(nx.all_shortest_paths(g, nid(a), nid(b)))
    return len(ps[0]) - 1, sorted({x for p in ps for x in p[1:-1]})


def rank(typ: str, label: str, direction: str = "any") -> list[str]:
    score: dict[str, int] = defaultdict(int)
    for e in EDGES:
        if e["type"] != typ:
            continue
        ends = {"out": [e["source"]], "in": [e["target"]]}.get(direction, [e["source"], e["target"]])
        for x in ends:
            if NODES[x]["label"] == label:
                score[x] += len(e["dates"])
    return [q for q, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))][:3]


def questions() -> list[dict]:
    Q = []

    def add(question, kind, ents, gold, metric="recall", **extra):
        assert gold, question
        Q.append({"id": f"g{len(Q) + 1}", "kind": kind, "question": question, "entities": ents, "metric": metric,
                  "gold": gold, "gold_names": [NODES[g]["name"] for g in gold], **extra})

    put, rus, ukr, vn = nid("Vladimir Putin"), nid("Russia"), nid("Ukraine"), nid("Vietnam")
    # 1-hop
    add("Vladimir Putin đã điện đàm với những ai?", "1-hop", ["Vladimir Putin"], top(acts(put, "PHONE_CALL")))
    add("Những quốc gia nào đã trừng phạt Nga?", "1-hop", ["Russia"], top(acts(rus, "SANCTIONED", "in", "Country")))
    add("Những nước nào viện trợ quân sự cho Ukraine?", "1-hop", ["Ukraine"], top(acts(ukr, "MILITARY_AID", "in", "Country")))
    add("Việt Nam đã nâng cấp quan hệ với những nước nào?", "1-hop", ["Vietnam"], top(acts(vn, "UPGRADED_PARTNERSHIP", label="Country")))
    add("Phạm Minh Chính đã thăm những nước nào?", "1-hop", ["Phạm Minh Chính"],
        top(acts(nid("Phạm Minh Chính"), "VISITED", "out", "Country")))
    add("Những nước nào đã trục xuất nhà ngoại giao Nga?", "1-hop", ["Russia"],
        top(acts(rus, "EXPELLED_DIPLOMAT", "in", "Country")))
    add("Donald Trump đã hội đàm với những ai?", "1-hop", ["Donald Trump"], top(acts(nid("Donald Trump"), "MET_WITH")))
    add("Liên minh châu Âu đã viện trợ kinh tế cho những nước nào?", "1-hop", ["European Union"],
        top(acts(nid("European Union"), "ECONOMIC_AID", "out", "Country")))
    # two conditions on the same answer
    add("Những nước nào vừa trừng phạt Nga vừa viện trợ quân sự cho Ukraine?", "2 điều kiện", ["Russia", "Ukraine"],
        top(both(acts(rus, "SANCTIONED", "in", "Country"), acts(ukr, "MILITARY_AID", "in", "Country"))))
    add("Những ai đã điện đàm với cả Vladimir Putin và Donald Trump?", "2 điều kiện", ["Vladimir Putin", "Donald Trump"],
        top(both(acts(put, "PHONE_CALL"), acts(nid("Donald Trump"), "PHONE_CALL"))))
    add("Những ai đã hội đàm với cả Tô Lâm và Tập Cận Bình?", "2 điều kiện", ["Tô Lâm", "Xi Jinping"],
        top(both(acts(nid("Tô Lâm"), "MET_WITH"), acts(nid("Xi Jinping"), "MET_WITH"))))
    # 2-hop through a membership
    for q, org, base in [
        ("Việt Nam đã nâng cấp quan hệ với những nước ASEAN nào?", "ASEAN", acts(vn, "UPGRADED_PARTNERSHIP", label="Country")),
        ("Những nước thành viên NATO nào đã trừng phạt Nga?", "NATO", acts(rus, "SANCTIONED", "in", "Country")),
        ("Những nước EU nào đã viện trợ quân sự cho Ukraine?", "European Union", acts(ukr, "MILITARY_AID", "in", "Country")),
        ("Những nước thành viên EU nào đã ký kết với Việt Nam?", "European Union", acts(vn, "SIGNED_AGREEMENT", label="Country")),
        ("Những nước G7 nào đã lên án Nga?", "G7", acts(rus, "CONDEMNED", "in", "Country")),
    ]:
        add(q, "2-hop", [org] + [NODES[x]["name"] for x in (vn, rus, ukr) if NODES[x]["name"] in q
                                 or NODES[x]["name_vi"] in q], top({k: v for k, v in base.items() if k in members(org)}))
    # 3-hop: organization -> member countries -> their leaders (in office at the time) -> action
    add("Lãnh đạo các nước ASEAN nào đã hội đàm với Tô Lâm?", "3-hop", ["ASEAN", "Tô Lâm"],
        top(leaders_acting(members("ASEAN"), "Tô Lâm", "MET_WITH")))
    add("Lãnh đạo các nước G7 nào đã điện đàm với Vladimir Putin?", "3-hop", ["G7", "Vladimir Putin"],
        top(leaders_acting(members("G7"), "Vladimir Putin", "PHONE_CALL")))
    add("Lãnh đạo các nước NATO nào đã hội đàm với Volodymyr Zelenskyy?", "3-hop", ["NATO", "Volodymyr Zelenskyy"],
        top(leaders_acting(members("NATO"), "Volodymyr Zelenskyy", "MET_WITH")))
    add("Lãnh đạo các nước EU nào đã thăm Việt Nam?", "3-hop", ["European Union", "Vietnam"],
        top({p: ds for p, ds in acts(vn, "VISITED", "in", "Person").items()
             if any(a <= d and (not b or d <= b) for d in ds for c in members("European Union") for a, b in terms(p, c))}))
    # shared Agreement / Event
    add("Israel và UAE cùng tham gia những hiệp định nào?", "2 điều kiện", ["Israel", "United Arab Emirates"],
        top(both(acts(nid("Israel"), "PARTY_TO", "out"), acts(nid("United Arab Emirates"), "PARTY_TO", "out"))))
    # paths
    for a, b in [("Phạm Minh Chính", "Justin Trudeau"), ("Hun Sen", "Joe Biden"), ("Kim Jong-un", "Anthony Albanese"),
                 ("Lương Cường", "Javier Milei")]:
        hops, via = contact_paths(a, b)
        add(f"{a} và {b} được kết nối với nhau như thế nào?", "đường đi", [a, b], via, metric="path", hops=hops)
    # rankings by number of news sentences
    add("Nhà lãnh đạo nào có nhiều cuộc điện đàm nhất?", "xếp hạng", [], rank("PHONE_CALL", "Person"))
    add("Nhà lãnh đạo nào đi thăm nước ngoài nhiều nhất?", "xếp hạng", [], rank("VISITED", "Person", "out"))
    add("Tổ chức nào lên án nhiều nhất?", "xếp hạng", [], rank("CONDEMNED", "Organization", "out"))
    # time filter
    add("Từ năm 2025, những nước nào đã trừng phạt Nga?", "thời gian", ["Russia"],
        top(acts(rus, "SANCTIONED", "in", "Country", since="2025")))
    add("Từ năm 2025, những ai đã thăm Việt Nam?", "thời gian", ["Vietnam"], top(acts(vn, "VISITED", "in", "Person", since="2025")))
    add("Từ năm 2025, Iran đã lên án những ai?", "thời gian", ["Iran"], top(acts(nid("Iran"), "CONDEMNED", "out", since="2025")))
    return Q


def main() -> None:
    qs = questions()
    OUT.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in qs), encoding="utf-8")
    for q in qs:
        print(f"{q['id']:>4} {q['kind']:<12} {q['question'][:62]:<62} -> {', '.join(q['gold_names'])}")
    print(f"{len(qs)} questions -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
