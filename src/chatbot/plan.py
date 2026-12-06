"""The query plan: a small language for multi-hop questions, filled in by the language model or by rules.

A <= 9B model is unreliable at free-form Cypher. It writes statements in the word order of the question, such as
"x SANCTIONED E1", with relations from a closed list, entities E1, E2, ... found by the linker, and x (the answer), y, z
as unknowns. to_plan() turns the statements into chains of hops and works out the directions; graph.py runs one
parameterised Cypher query per hop. (A first version asked the model for the hops and their in / out directions directly;
a 4B model often got the direction and the number of hops wrong.)
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, deque
from typing import Literal

from pydantic import BaseModel, Field

from .linker import Mention, parse_dates, strip_tones

DIPLOMATIC = ["MET_WITH", "PHONE_CALL", "VISITED", "SIGNED_AGREEMENT", "UPGRADED_PARTNERSHIP", "MILITARY_AID",
              "ECONOMIC_AID", "SANCTIONED", "EXPELLED_DIPLOMAT", "CONDEMNED", "SUPPORTED"]
CONTACT = ["MET_WITH", "PHONE_CALL", "VISITED", "SIGNED_AGREEMENT"]
SYMMETRIC = {"MET_WITH", "PHONE_CALL", "SIGNED_AGREEMENT", "UPGRADED_PARTNERSHIP"}
STRUCTURAL = ["LEADER_OF", "AMBASSADOR_OF", "MEMBER_OF", "PARTY_TO", "ATTENDED"]

Rel = Literal["MET_WITH", "PHONE_CALL", "VISITED", "SIGNED_AGREEMENT", "UPGRADED_PARTNERSHIP", "MILITARY_AID",
              "ECONOMIC_AID", "SANCTIONED", "EXPELLED_DIPLOMAT", "CONDEMNED", "SUPPORTED",
              "LEADER_OF", "AMBASSADOR_OF", "MEMBER_OF", "PARTY_TO", "ATTENDED"]
Label = Literal["Country", "Person", "Organization", "Agreement", "Event", "Any"]
Role = Literal["", "head_of_state", "head_of_government", "foreign_minister", "defence_minister", "vice_president", "org_head"]
Intent = Literal["find", "path", "between", "profile", "rank", "community", "none"]


class Hop(BaseModel):
    rels: list[Rel] = Field(min_length=1, max_length=16)
    dir: Literal["out", "in", "any"] = "any"
    to: Label = "Any"
    role: Role = ""


class Chain(BaseModel):
    start: str
    hops: list[Hop] = Field(min_length=1, max_length=3)
    neg: bool = False   # the answer must NOT be reachable this way


class Plan(BaseModel):
    intent: Intent
    chains: list[Chain] = Field(default_factory=list, max_length=3)
    combine: Literal["and", "or", "not"] = "and"
    entities: list[str] = Field(default_factory=list)
    metric: Literal["", "pagerank", "degree", "betweenness", "relation"] = ""
    rank_rels: list[Rel] = Field(default_factory=list)
    rank_dir: Literal["out", "in", "any"] = "any"
    label: Label = "Any"

    @property
    def negative(self) -> bool:
        return any(c.neg for c in self.chains)

    def model_post_init(self, _) -> None:
        if self.combine == "not":  # shorthand: the first chain holds, the others do not
            for c in self.chains[1:]:
                c.neg = True
            self.combine = "and"


# relation names offered to the model -> (relations in the graph, role filter)
ROLE_REL = {"HEAD_OF_STATE_OF": "head_of_state", "HEAD_OF_GOVERNMENT_OF": "head_of_government",
            "FOREIGN_MINISTER_OF": "foreign_minister", "DEFENCE_MINISTER_OF": "defence_minister"}
MODEL_RELS = ["MET_WITH", "PHONE_CALL", "VISITED", "SIGNED_AGREEMENT", "UPGRADED_PARTNERSHIP", "MILITARY_AID", "ECONOMIC_AID",
              "ANY_AID", "SANCTIONED", "EXPELLED_DIPLOMAT", "CONDEMNED", "SUPPORTED", "LEADER_OF", *ROLE_REL, "AMBASSADOR_OF",
              "MEMBER_OF", "PARTY_TO", "ATTENDED"]
SUBJECT = {"LEADER_OF": {"Person"}, "AMBASSADOR_OF": {"Person"}, "MEMBER_OF": {"Country"}, "PARTY_TO": {"Country", "Person", "Organization"},
           "ATTENDED": {"Country", "Person", "Organization"}}
OBJECT = {"LEADER_OF": {"Country", "Organization"}, "AMBASSADOR_OF": {"Country"}, "MEMBER_OF": {"Organization"},
          "PARTY_TO": {"Agreement"}, "ATTENDED": {"Event"}}

SYSTEM = """Bạn chuyển câu hỏi về mạng lưới ngoại giao thành JSON. Chỉ trả về JSON.

Ẩn số: x là thứ câu hỏi muốn tìm; y, z là thứ trung gian. Thực thể đã biết: E1, E2, ...
Mỗi điều kiện là một mệnh đề [chủ thể, HÀNH_ĐỘNG, đối tượng], chủ thể là bên LÀM hành động:
"x trừng phạt E1" = ["x","SANCTIONED","E1"]; "x bị E1 trừng phạt" = ["E1","SANCTIONED","x"].
"read" đọc lại câu hỏi trước khi viết mệnh đề: nói rõ y, z, x là ai. Cụm "các nước...", "những người..." làm trung gian là y (hoặc z), KHÔNG phải x; x chỉ là thứ sau chữ "nào", "ai", "gì".
Viết vừa đủ mệnh đề: mỗi hành động trong "Hành động thấy trong câu" là một mệnh đề (danh sách này có thể sót), không thêm mệnh đề thừa.

HÀNH_ĐỘNG:
MET_WITH gặp, hội đàm | PHONE_CALL điện đàm | VISITED thăm | SIGNED_AGREEMENT ký kết | UPGRADED_PARTNERSHIP nâng cấp quan hệ, đối tác chiến lược
MILITARY_AID viện trợ quân sự, vũ khí | ECONOMIC_AID viện trợ kinh tế, nhân đạo | ANY_AID viện trợ nói chung
SANCTIONED trừng phạt | EXPELLED_DIPLOMAT trục xuất, triệu hồi nhà ngoại giao | CONDEMNED lên án, chỉ trích | SUPPORTED ủng hộ
HEAD_OF_STATE_OF nguyên thủ, tổng thống của | HEAD_OF_GOVERNMENT_OF thủ tướng, đứng đầu chính phủ của | FOREIGN_MINISTER_OF ngoại trưởng của | DEFENCE_MINISTER_OF bộ trưởng quốc phòng của | LEADER_OF lãnh đạo nói chung của | AMBASSADOR_OF đại sứ tại
MEMBER_OF nước là thành viên của tổ chức | PARTY_TO là bên ký thỏa thuận | ATTENDED tham dự sự kiện

types: kiểu của x, y, z: Country (nước), Person (ai, người), Organization (tổ chức), Agreement, Event.
not: các mệnh đề phủ định (không, chưa từng).

intent:
find = tìm x thỏa các mệnh đề
path = hai thực thể nối với nhau QUA AI, trung gian nào
between = quan hệ, tương tác giữa hai thực thể
profile = giới thiệu, thông tin về một thực thể
rank = ai / nước nào NHẤT toàn mạng. metric: pagerank (ảnh hưởng, quan trọng), degree (nhiều kết nối), betweenness (cầu nối), relation (làm hoặc bị làm một hành động nhiều nhất, ghi một mệnh đề với x và y)
community = cộng đồng, nhóm của một thực thể
none = không liên quan đến ngoại giao
Bỏ qua thời gian trong câu hỏi."""

_F = '{"read":"%s","intent":"find","facts":%s,"not":%s,"types":%s}'
EXAMPLES: list[tuple[str, str, str]] = [
    ("Những nước nào đã lên án Syria?", "E1 = Syria (Country)", _F % ('x = nước lên án E1', '[["x","CONDEMNED","E1"]]', "[]", '{"x":"Country"}')),
    ("Belarus bị nước nào trừng phạt?", "E1 = Belarus (Country)", _F % ('x = nước trừng phạt E1', '[["x","SANCTIONED","E1"]]', "[]", '{"x":"Country"}')),
    ("Pháp đã trừng phạt nước nào?", "E1 = Pháp (Country)", _F % ('x = nước bị E1 trừng phạt', '[["E1","SANCTIONED","x"]]', "[]", '{"x":"Country"}')),
    ("Olaf Scholz đã điện đàm với ai?", "E1 = Olaf Scholz (Person)", _F % ('x = người E1 điện đàm', '[["E1","PHONE_CALL","x"]]', "[]", '{"x":"Person"}')),
    ("OPEC gồm những nước nào?", "E1 = OPEC (Organization)", _F % ('x = nước thành viên E1', '[["x","MEMBER_OF","E1"]]', "[]", '{"x":"Country"}')),
    ("Nước nào vừa viện trợ quân sự cho Đài Loan vừa lên án Syria?", "E1 = Đài Loan (Country); E2 = Syria (Country)",
     _F % ('x = nước viện trợ quân sự cho E1, và x lên án E2', '[["x","MILITARY_AID","E1"],["x","CONDEMNED","E2"]]', "[]", '{"x":"Country"}')),
    ("Ai từng gặp cả Olaf Scholz và Rishi Sunak?", "E1 = Olaf Scholz (Person); E2 = Rishi Sunak (Person)",
     _F % ('x = người gặp E1, và x gặp E2', '[["x","MET_WITH","E1"],["x","MET_WITH","E2"]]', "[]", '{"x":"Person"}')),
    ("Nước nào bị cả Canada và Úc lên án?", "E1 = Canada (Country); E2 = Úc (Country)",
     _F % ('x = nước bị E1 lên án, và bị E2 lên án', '[["E1","CONDEMNED","x"],["E2","CONDEMNED","x"]]', "[]", '{"x":"Country"}')),
    ("Thành viên Liên minh châu Phi nào chưa từng ký kết với Nhật Bản?", "E1 = Liên minh châu Phi (Organization); E2 = Nhật Bản (Country)",
     _F % ('x = nước thành viên E1, x không ký kết với E2', '[["x","MEMBER_OF","E1"]]', '[["x","SIGNED_AGREEMENT","E2"]]', '{"x":"Country"}')),
    ("Những người Joe Biden từng gặp đã đến thăm nước nào?", "E1 = Joe Biden (Person)",
     _F % ('y = người E1 gặp; x = nước được y thăm', '[["E1","MET_WITH","y"],["y","VISITED","x"]]', "[]", '{"x":"Country","y":"Person"}')),
    ("Các nước thuộc Mercosur đã viện trợ cho nước nào?", "E1 = Mercosur (Organization)",
     _F % ('y = nước thành viên E1; x = nước nhận viện trợ của y', '[["y","MEMBER_OF","E1"],["y","ANY_AID","x"]]', "[]", '{"x":"Country","y":"Country"}')),
    ("Ai là tổng thống của các nước bị Canada lên án?", "E1 = Canada (Country)",
     _F % ('y = nước bị E1 lên án; x = tổng thống của y', '[["E1","CONDEMNED","y"],["x","HEAD_OF_STATE_OF","y"]]', "[]", '{"x":"Person","y":"Country"}')),
    ("Thủ tướng của các nước ủng hộ Palestine đã gặp những ai?", "E1 = Palestine (Country)",
     _F % ('z = nước ủng hộ E1; y = thủ tướng của z; x = người y gặp', '[["z","SUPPORTED","E1"],["y","HEAD_OF_GOVERNMENT_OF","z"],["y","MET_WITH","x"]]', "[]",
           '{"x":"Person","y":"Person","z":"Country"}')),
    ("Narendra Modi nối với Olaf Scholz qua những ai?", "E1 = Narendra Modi (Person); E2 = Olaf Scholz (Person)", '{"read":"đường nối E1 với E2","intent":"path"}'),
    ("Giữa Ai Cập và Ethiopia có những hoạt động gì?", "E1 = Ai Cập (Country); E2 = Ethiopia (Country)", '{"read":"quan hệ giữa E1 và E2","intent":"between"}'),
    ("Quốc gia nào bị lên án nhiều nhất?", "(không có)",
     '{"read":"x = nước BỊ lên án nhiều nhất, y lên án x","intent":"rank","metric":"relation","facts":[["y","CONDEMNED","x"]],"types":{"x":"Country"}}'),
    ("Ai gọi điện nhiều nhất?", "(không có)",
     '{"read":"x = người gọi điện nhiều nhất, x gọi cho y","intent":"rank","metric":"relation","facts":[["x","PHONE_CALL","y"]],"types":{"x":"Person"}}'),
    ("Tổ chức nào có ảnh hưởng nhất trong mạng?", "(không có)", '{"read":"x = tổ chức ảnh hưởng nhất","intent":"rank","metric":"pagerank","types":{"x":"Organization"}}'),
    ("Lãnh đạo các nước mà Canada ủng hộ đã ký kết với nước nào?", "E1 = Canada (Country)",
     _F % ('z = nước được E1 ủng hộ; y = lãnh đạo của z; x = nước y ký kết',
           '[["E1","SUPPORTED","z"],["y","LEADER_OF","z"],["y","SIGNED_AGREEMENT","x"]]', "[]", '{"x":"Country","y":"Person","z":"Country"}')),
    ("Jens Stoltenberg là ai?", "E1 = Jens Stoltenberg (Person)", '{"read":"giới thiệu E1","intent":"profile"}'),
    ("Nhật Bản thuộc nhóm nào trong mạng?", "E1 = Nhật Bản (Country)", '{"read":"nhóm của E1","intent":"community"}'),
    ("Hôm nay trời có mưa không?", "(không có)", '{"read":"không liên quan đến ngoại giao","intent":"none"}'),
]


def describe(ments: list[Mention], linker) -> str:
    return "; ".join(f"E{i} = {linker.name(m.id)} ({linker.nodes[m.id]['label']})" for i, m in enumerate(ments, 1)) or "(không có)"


def actions(question: str) -> list[str]:
    """Relation names spotted in the question by keywords, in text order: a hint for the model and a completeness check."""
    found = [(s, {"AID": "ANY_AID"}.get(v, v)) for s, _, v in _verbs(question) if v != "LEADER_OF"]
    for name, rx in _OFFICES:
        found += [(m.start(), name) for m in _find(rx, question)]
    if not any(n == "MEMBER_OF" for _, n in found):  # "các nước BRICS", "các nước thuộc ..."
        found += [(m.start(), "MEMBER_OF") for m in re.finditer(r"(?:nước|quốc gia)\s+(?:thuộc\b|khối\b|(?=[A-Z]{2}|[A-Z]\d))", question)]
    return [n for _, n in sorted(found)]


def word_order(question: str, ments: list[Mention]) -> dict[tuple[str, str], str]:
    """(entity, relation) -> "s" or "o" where the wording leaves no doubt: "trừng phạt Nga" (object), "bị Mỹ trừng phạt"
    and "Nga đã trừng phạt" (subject). Small models mix up the two sides of a relation."""
    q = unicodedata.normalize("NFC", question).strip()  # same length as the text the linker saw
    out: dict[tuple[str, str], str] = {}
    for v0, v1, rel in _verbs(q):
        rels = ["MILITARY_AID", "ECONOMIC_AID"] if rel == "AID" else [rel]
        if rel not in DIPLOMATIC + ["AID"] or set(rels) <= SYMMETRIC:
            continue
        passive = bool(_find(r"(?<!\w)(?:bị|được)(?!\w)[^,]{0,25}$", q[:v0]))
        if not passive:  # the question word itself: "... cho nước nào" (object), "nước nào đã ..." (subject)
            if _find(r"^\s*(?:(?:cho|tới|đến|của)\s+)*(?:(?:những|các)\s+)?(?:ai|(?:nước|quốc gia|tổ chức|người)\s+nào)(?!\w)", q[v1:]):
                out.update({("x", x): "o" for x in rels})
            elif _find(r"(?:^|\s)(?:ai|(?:nước|quốc gia|tổ chức|người)\s+nào)\s+(?:(?:đã|từng|đang|vừa)\s+)*$", q[:v0]):
                out.update({("x", x): "s" for x in rels})
        for i, m in enumerate(ments, 1):
            side = ""
            if m.start >= v1 and not passive and _find(r"^\s*(?:(?:cho|tới|đến|nhà ngoại giao|đại sứ|của|cả|against|to)\s+)*$", q[v1:m.start]):
                side = "o"
            elif m.end <= v0 and _find(r"(?<!\w)(?:bị|được)\s+(?:(?:cả|nước)\s+)*$", q[:m.start]) and not q[m.end:v0].strip():
                side = "s"
            elif m.end <= v0 and not passive and _find(r"^\s*(?:(?:đã|từng|đang|có|has|have)\s+)*$", q[m.end:v0]) \
                    and not _find(r"(?:nước|người|những|các|mà|của|cho|với|thuộc|viên)\s+$", q[:m.start]):
                side = "s"
            if side:
                out.update({(f"E{i}", x): side for x in rels})
    return out


def _user(question: str, entities: str) -> str:
    return f"Câu hỏi: {question}\nThực thể: {entities}\nHành động thấy trong câu: {', '.join(actions(question)) or '(không có)'}"


def messages(question: str, ments: list[Mention], linker) -> list[dict]:
    out = [{"role": "system", "content": SYSTEM}]
    for q, ents, js in EXAMPLES:
        out += [{"role": "user", "content": _user(q, ents)}, {"role": "assistant", "content": js}]
    return out + [{"role": "user", "content": _user(question, describe(ments, linker))}]


def schema(n_entities: int) -> dict:
    """JSON schema for constrained decoding; only the entities of this question can be named."""
    term = {"enum": ["x", "y", "z"] + [f"E{i}" for i in range(1, n_entities + 1)]}
    facts = {"type": "array", "maxItems": 4, "items": {"type": "array", "prefixItems": [term, {"enum": MODEL_RELS}, term]}}
    kind = {"enum": ["Country", "Person", "Organization", "Agreement", "Event"]}
    types = {"type": "object", "properties": {v: kind for v in "xyz"}, "required": ["x"], "additionalProperties": False}
    read = {"type": "string", "maxLength": 160}  # a short restatement first: it stops a small model from dropping steps
    const = lambda v: {"const": v}  # noqa: E731
    alt = [{"type": "object", "properties": {"read": read, "intent": const("find"), "facts": facts | {"minItems": 1}, "not": facts, "types": types},
            "required": ["read", "intent", "facts", "not", "types"], "additionalProperties": False},
           {"type": "object", "properties": {"read": read, "intent": const("rank"), "metric": {"enum": ["pagerank", "degree", "betweenness"]}, "types": types},
            "required": ["read", "intent", "metric", "types"], "additionalProperties": False},
           {"type": "object", "properties": {"read": read, "intent": const("rank"), "metric": const("relation"), "facts": facts | {"minItems": 1, "maxItems": 1},
                                             "types": types}, "required": ["read", "intent", "metric", "facts", "types"], "additionalProperties": False}]
    simple = ["none"] + (["profile", "community"] if n_entities else []) + (["path", "between"] if n_entities > 1 else [])
    alt.append({"type": "object", "properties": {"read": read, "intent": {"enum": simple}}, "required": ["read", "intent"], "additionalProperties": False})
    return {"anyOf": alt}


_VARS = {"x", "y", "z"}


def _fact(f: list, types: dict[str, str]) -> tuple[str, list[str], str, str]:
    """[subject, relation, object] -> (subject, graph relations, object, role); swaps the sides if the node types demand it."""
    if not (isinstance(f, list) and len(f) == 3) or f[1] not in MODEL_RELS:
        raise ValueError(f"invalid statement {f}")
    s, name, o = f
    if name == "PARTY_TO" and not {types.get(s), types.get(o)} & {"Agreement"}:
        name = "SIGNED_AGREEMENT"  # between two parties
    role = ROLE_REL.get(name, "")
    rels = ["LEADER_OF"] if role else ["MILITARY_AID", "ECONOMIC_AID"] if name == "ANY_AID" else [name]
    if rels[0] in SUBJECT:
        ts, to, ok_s, ok_o = types.get(s), types.get(o), SUBJECT[rels[0]], OBJECT[rels[0]]
        if (s in _VARS) != (o in _VARS):  # the known entity decides which side it can be on
            swap = (ts not in ok_s and ts in ok_o) if o in _VARS else (to not in ok_o and to in ok_s)
        else:
            swap = (ts and ts not in ok_s and ts in ok_o) and (to and to not in ok_o and to in ok_s)
        if swap:
            s, o = o, s
        for v, ok in ((s, ok_s), (o, ok_o)):  # and the relation decides the type of an unknown
            if v in _VARS and types.get(v) not in ok:
                types[v] = min(ok) if len(ok) < 3 else "Any"
    return s, rels, o, role


def missing_steps(question: str, plan: Plan) -> list[str]:
    """Actions named in the question that the plan does not use (a dropped step changes the question)."""
    named = actions(question)
    if plan.intent == "rank":
        return [n for n in named if n in DIPLOMATIC + ["ANY_AID"]] if plan.metric != "relation" else []
    if plan.intent != "find":
        return []
    hops = [h for c in plan.chains for h in c.hops]
    used, roles = {x for h in hops for x in h.rels}, {h.role for h in hops}
    same = {"ANY_AID": {"MILITARY_AID", "ECONOMIC_AID"}, "ATTENDED": {"ATTENDED", "MEMBER_OF"},
            "SIGNED_AGREEMENT": {"SIGNED_AGREEMENT", "PARTY_TO", "UPGRADED_PARTNERSHIP"}}
    return list(dict.fromkeys(n for n in named if (ROLE_REL[n] not in roles if n in ROLE_REL else
                                                   n != "LEADER_OF" and not same.get(n, {n}) & used)))


def to_plan(raw: str, question: str, ments: list[Mention], linker) -> Plan:
    """Model output -> executable plan. Raises ValueError if it does not describe a query."""
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        raise ValueError("no JSON object")
    d = json.loads(m[0])  # JSONDecodeError is a ValueError
    ids = [f"E{i}" for i in range(1, len(ments) + 1)]
    intent = d.get("intent")
    if intent == "none":
        return Plan(intent="none")
    if intent in ("path", "between", "profile", "community"):
        need = 2 if intent in ("path", "between") else 1
        if len(ids) < need:
            raise ValueError(f"{intent} needs {need} entities")
        return Plan(intent=intent, entities=ids[:need])
    declared = {k: v for k, v in (d.get("types") or {}).items() if k in ("x", "y", "z")}
    types = declared | {e: linker.nodes[x.id]["label"] for e, x in zip(ids, ments)}
    if intent == "rank":
        metric, label = d.get("metric") or "pagerank", declared.get("x", "Any")
        if metric != "relation":
            return Plan(intent="rank", metric=metric, label=label)
        s, rels, o, _ = _fact((d.get("facts") or [None])[0], types)
        return Plan(intent="rank", metric="relation", rank_rels=rels, label=label,
                    rank_dir="any" if set(rels) <= SYMMETRIC else "out" if s == "x" else "in")
    if intent != "find":
        raise ValueError(f"unknown intent {intent}")

    facts = [(*_fact(f, types), neg) for key, neg in (("facts", False), ("not", True)) for f in d.get(key) or []]
    sides = word_order(question, ments)

    def turn(only_x: bool) -> None:
        for i, (a, rels, b, role, neg) in enumerate(facts):
            if (a == "x" or b == "x") == only_x or not only_x:
                wrong = lambda t, side: (t == "x") == only_x and sides.get((t, rels[0])) == side  # noqa: B023, E731
                if wrong(a, "o") or wrong(b, "s"):
                    facts[i] = (b, rels, a, role, neg)

    turn(only_x=False)
    # "y = ..., x = leader of y, z = people x met" for "... met whom?": the question word is last, so the far end is the answer
    var_uses = Counter(t for f in facts for t in (f[0], f[2]) if t in _VARS)
    ends = [v for v, n in var_uses.items() if n == 1 and not any(v in (f[0], f[2]) and {f[0], f[2]} & set(ids) for f in facts)]
    if var_uses["x"] > 1 and len(ends) == 1 and _find(r"(?<!\w)(?:ai|nào|gì)\W*$", question):
        swap = {"x": ends[0], ends[0]: "x"}
        facts = [(swap.get(a, a), rels, swap.get(b, b), role, neg) for a, rels, b, role, neg in facts]
        types["x"], types[ends[0]] = types.get(ends[0], "Any"), types.get("x", "Any")
    if not any({f[0], f[2]} & set(ids) and "x" in (f[0], f[2]) for f in facts):  # x next to an entity is already settled
        turn(only_x=True)
    denied = [f[:4] for f in facts if f[4]]  # "met A but not B": the model sometimes also writes "met B" as a fact
    facts = [f for i, f in enumerate(facts) if f[0] != f[2] and f not in facts[:i] and (f[4] or f[:4] not in denied)]
    said = set(actions(question))
    for f in facts:  # "any aid" although the question names the kind
        if len(f[1]) == 2 and (kind := said & set(f[1])) and len(kind) == 1 and "ANY_AID" not in said:
            f[1][:] = list(kind)
    if bad := {t for f in facts for t in (f[0], f[2])} - {"x", "y", "z", *ids}:
        raise ValueError(f"unknown entity {sorted(bad)}")
    chains = []
    for i, f in enumerate(facts):  # every statement with a known entity starts a chain that must lead to x
        for start, var in ((f[0], f[2]), (f[2], f[0])):
            if start not in ids or var in ids:
                continue
            queue, seen = deque([(var, [i])]), {var}
            while queue:
                at, used = queue.popleft()
                if at == "x":
                    hops, cur = [], start
                    for j in used:
                        s, rels, o, role, _ = facts[j]
                        nxt = o if s == cur else s
                        hops.append(Hop(rels=rels, dir="any" if set(rels) <= SYMMETRIC else "out" if s == cur else "in",
                                        to=types.get(nxt, "Any"), role=role))
                        cur = nxt
                    if len(hops) > 3:
                        raise ValueError("more than 3 hops")
                    chains.append(Chain(start=start, hops=hops, neg=any(facts[j][4] for j in used)))
                    break
                for j, (s, _, o, _, _) in enumerate(facts):
                    if j not in used and at in (s, o) and (nxt := o if s == at else s) not in seen and nxt not in ids:
                        seen.add(nxt)
                        queue.append((nxt, used + [j]))
    chains.sort(key=lambda c: c.neg)
    if not chains or chains[0].neg:
        raise ValueError(f"các mệnh đề phải nối từ {', '.join(ids)} tới x và dùng đủ: {', '.join(actions(question))}")
    return Plan(intent="find", chains=chains[:3])


# ---------------------------------------------------------------- rule planner (baseline, and fallback without a model)
_VERBS = [
    ("MILITARY_AID", r"viện trợ quân sự|viện trợ vũ khí|cung cấp vũ khí|hỗ trợ quân sự|gửi vũ khí|military aid|\barm(?:ed|s)\b"),
    ("ECONOMIC_AID", r"viện trợ kinh tế|viện trợ nhân đạo|hỗ trợ tài chính|cho vay|economic aid|humanitarian aid"),
    ("AID", r"viện trợ|\baid(?:ed)?\b"),
    ("SANCTIONED", r"trừng phạt|cấm vận|sanction(?:ed|s)?"),
    ("EXPELLED_DIPLOMAT", r"trục xuất|triệu hồi|cắt đứt quan hệ|expel(?:led|s)?|recall(?:ed)?"),
    ("CONDEMNED", r"lên án|chỉ trích|phản đối|condemn(?:ed|s)?|critici[sz]ed?"),
    ("SUPPORTED", r"ủng hộ|support(?:ed|s)?"),
    ("PHONE_CALL", r"điện đàm|gọi điện|phone(?:d)?|called"),
    ("UPGRADED_PARTNERSHIP", r"nâng cấp quan hệ|đối tác chiến lược|đối tác toàn diện|nâng cấp|strategic partnership|upgraded"),
    ("SIGNED_AGREEMENT", r"ký kết|ký thỏa thuận|ký hiệp định|ký với|đã ký|ký|signed"),
    ("VISITED", r"đến thăm|sang thăm|thăm|visit(?:ed|s)?"),
    ("MET_WITH", r"hội đàm|hội kiến|gặp gỡ|gặp|tiếp xúc|met|meet"),
    ("ATTENDED", r"tham dự|tham gia hội nghị|dự hội nghị|attend(?:ed)?"),
    ("MEMBER_OF", r"thành viên|thuộc khối|members? of"),
    ("AMBASSADOR_OF", r"đại sứ|ambassador"),
    ("LEADER_OF", r"lãnh đạo|đứng đầu|leaders?"),
]


# an office as a step: "thủ tướng (của) các nước ...", "ngoại trưởng những nước ..." (a named office is resolved by the linker)
_OF = r"(?=\s+(?:của\s+|of\s+)?(?:các|những|nước|khối|thành viên|countries|the countries))"
_OFFICES = [("HEAD_OF_STATE_OF", r"(?:nguyên thủ|(?<!phó )tổng thống|presidents?)" + _OF),
            ("HEAD_OF_GOVERNMENT_OF", r"(?:(?<!phó )thủ tướng|lãnh đạo chính phủ|đứng đầu chính phủ|prime ministers?)" + _OF),
            ("FOREIGN_MINISTER_OF", r"(?:ngoại trưởng|bộ trưởng ngoại giao|foreign ministers?)" + _OF),
            ("DEFENCE_MINISTER_OF", r"(?:bộ trưởng quốc phòng|defen[cs]e ministers?)" + _OF),
            ("LEADER_OF", r"(?:nhà lãnh đạo|lãnh đạo|leaders?)" + _OF)]


def _find(rx: str, q: str) -> list[re.Match]:
    """Regex matches; a question typed without tone marks is compared with tone-less patterns."""
    return list(re.finditer(strip_tones(rx) if q.isascii() else rx, q, re.I))


def _verbs(q: str) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    for rel, rx in _VERBS:
        for m in _find(rf"(?<!\w)(?:{rx})(?!\w)", q):
            if not any(m.start() < e and s < m.end() for s, e, _ in out):
                out.append((m.start(), m.end(), rel))
    return sorted(out)


def _target(q: str) -> Label:
    if _find(r"(?:nước|quốc gia|thành viên)(?: \w+){0,4} nào|(?:những|các|bao nhiêu|mấy) (?:nước|quốc gia)|which countr|what countr", q):
        return "Country"
    if _find(r"tổ chức nào|những tổ chức|which organi", q):
        return "Organization"
    if _find(r"(?:hội nghị|sự kiện) nào|which (?:event|summit)", q):
        return "Event"
    if _find(r"(?:thỏa thuận|hiệp định) nào|which agreement", q):
        return "Agreement"
    if _find(r"\bai\b|những người|lãnh đạo nào|nhà lãnh đạo|who", q):
        return "Person"
    return "Any"


def rule_plan(question: str, ments: list[Mention], linker) -> Plan:
    """Keyword planner: one hop per entity; it has no notion of chained conditions."""
    q, low = question, question.lower()
    ids = [f"E{i}" for i in range(1, len(ments) + 1)]
    verbs, label = _verbs(q), _target(q)
    if _find(r"cộng đồng|nhóm nào|cùng nhóm|community", low) and ids:
        return Plan(intent="community", entities=ids[:1])
    if len(ids) >= 2 and _find(r"qua (?:những )?ai|kết nối|đường đi|trung gian|bao nhiêu bước|connected|path", low):
        return Plan(intent="path", entities=ids[:2])
    if _find(r"nhất|xếp hạng|top|most", low) and not ids:
        if verbs:
            rel = verbs[0][2]
            passive = bool(_find(r"\b(?:bị|được|nhận)\b", low))
            return Plan(intent="rank", metric="relation", label=label, rank_dir="any" if rel in SYMMETRIC else "in" if passive else "out",
                        rank_rels=["MILITARY_AID", "ECONOMIC_AID"] if rel == "AID" else [rel])
        metric = "betweenness" if _find(r"cầu nối|trung gian|bridge", low) else \
            "degree" if _find(r"kết nối|liên kết|bậc", low) else "pagerank"
        return Plan(intent="rank", metric=metric, label=label)
    if not ids:
        return Plan(intent="none")
    if not verbs:
        return Plan(intent="between", entities=ids[:2]) if len(ids) >= 2 else Plan(intent="profile", entities=ids[:1])
    chains = []
    for e, m in zip(ids, ments):
        s, t, rel = min(verbs, key=lambda v: min(abs(v[0] - m.end), abs(m.start - v[1])))  # nearest verb
        passive = bool(_find(r"\b(?:bị|được)\b[^,]{0,25}$", low[:s]))
        out = (m.start < s) != passive
        if rel in ("MEMBER_OF", "LEADER_OF", "AMBASSADOR_OF"):
            out = linker.nodes[m.id]["label"] == ("Country" if rel == "MEMBER_OF" else "Person")
        if rel == "ATTENDED":
            out = linker.nodes[m.id]["label"] != "Event"
        rels = ["MILITARY_AID", "ECONOMIC_AID"] if rel == "AID" else [rel]
        chains.append(Chain(start=e, hops=[Hop(rels=rels, dir="any" if rel in SYMMETRIC else "out" if out else "in", to=label)]))
    if len(ids) == 2 and label == "Any" and len(verbs) == 1:
        return Plan(intent="between", entities=ids)
    neg = _find(r"nhưng (?:không|chưa)|mà (?:không|chưa)|chưa từng|but not|never", low)
    return Plan(intent="find", chains=chains[:3], combine="not" if neg else "and")


def time_range(question: str) -> tuple[str, str]:
    return parse_dates(question)
