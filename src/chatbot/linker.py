"""Question -> graph nodes. Reuses the Wikidata alias dictionary and the role rules of preprocess.py.

Differences from news linking: only nodes that exist in the graph are returned, ties are broken by PageRank,
questions may be typed in lower case or without Vietnamese tone marks, and Agreement / Event names are matched too.
"""
from __future__ import annotations

import csv
import difflib
import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

import preprocess as pp

GRAPH = pp.ROOT / "data" / "graph"
# lower-case typing: "tổng thống mỹ" -> "Tổng thống mỹ" (the role patterns of preprocess.py are case-sensitive)
_ROLE_WORDS = re.compile(r"(?<!phó )\b(phó tổng thống|tổng thống|chủ tịch nước|quốc vương|nhà vua|nữ hoàng|phó thủ tướng|"
                         r"thủ tướng|ngoại trưởng|bộ trưởng ngoại giao|bộ trưởng bộ ngoại giao|bộ trưởng quốc phòng|"
                         r"bộ trưởng bộ quốc phòng|tổng thư ký|chủ tịch|tổng giám đốc)\b", re.I)
# common Vietnamese words that are also (parts of) names; never linked when typed in lower case
_COMMON = set("""anh đức nga mỹ ý úc áo bỉ pháp ấn nhật hàn trung hà lan nam bắc phi lào chính lâm minh hùng cường sơn
my nga duc phap an bi ao uc han nhat trung viet who una hay cho ban tin dan cuoc hoi""".split())
# ... except short country names, which are safe in these lower-case contexts
_SHORT = {"nga": "Q159", "mỹ": "Q30", "đức": "Q183", "pháp": "Q142", "úc": "Q408", "ý": "Q38", "lào": "Q819",
          "hà lan": "Q29999", "ba lan": "Q36", "thái lan": "Q869", "ấn độ": "Q668", "nhật bản": "Q17", "nhật": "Q17",
          "hàn quốc": "Q884", "bỉ": "Q31", "trung quốc": "Q148", "triều tiên": "Q423", "việt nam": "Q881",
          # English names missing from the alias table: Wikidata labels Q148 "People's Republic of China", and
          # 4-letter names are kept only when written in capitals (acronyms)
          "china": "Q148", "cuba": "Q241", "peru": "Q419", "laos": "Q819", "oman": "Q842", "fiji": "Q712"}
_AMBIGUOUS_ANH = re.compile(r"(?:nước|vương quốc|thủ tướng|ngoại trưởng|nhà vua|quốc vương|và|với|của)\s+(anh)\b", re.I)
_PRONOUN = re.compile(r"^\s+(?:ấy|ta|em|chị)\b", re.I)  # "anh ấy" is not the United Kingdom
# shorter / more usual Vietnamese names than the Wikidata labels
DISPLAY = {"Q145": "Anh", "Q30": "Mỹ", "Q212": "Ukraine", "Q7768": "ASEAN", "Q458": "EU", "Q155": "Brazil",
           "Q96": "Mexico", "Q334": "Singapore", "Q252": "Indonesia", "Q928": "Philippines", "Q833": "Malaysia"}


def strip_tones(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    return "".join(c for c in s if not unicodedata.combining(c))


_OA = {"òa": "oà", "óa": "oá", "ỏa": "oả", "õa": "oã", "ọa": "oạ", "òe": "oè", "óe": "oé", "ỏe": "oẻ", "õe": "oẽ", "ọe": "oẹ"}


def fix_tones(s: str) -> str:
    """preprocess.vn_norm also rewrites closed syllables ("toàn" -> "tòan"); undo that for display."""
    return re.sub(r"([òóỏõọ][ae])(?=[a-zA-Z])", lambda m: _OA[m[1]], s)


@dataclass
class Mention:
    id: str
    text: str
    start: int
    end: int
    via: str


def parse_dates(q: str) -> tuple[str, str]:
    """Time range named in the question ('' = open): 'năm 2025', '2024-2025', 'tháng 3/2025', 'từ 2023', 'trước 2024'."""
    low = q.lower()
    m = re.search(r"(?:tháng|month)\s*(\d{1,2})\s*(?:/|-|năm|\s)\s*(20\d\d)", low)
    if m and 1 <= int(m[1]) <= 12:
        y, mo = int(m[2]), int(m[1])
        last = date(y + mo // 12, mo % 12 + 1, 1) - timedelta(days=1)
        return f"{y}-{mo:02d}-01", last.isoformat()
    years = [int(y) for y in re.findall(r"\b(20[0-3]\d)\b", low)]
    if not years:
        return "", ""
    lo, hi = min(years), max(years)
    if lo == hi:
        if re.search(rf"(?:từ|kể từ|since|from)\s+(?:đầu\s+)?(?:năm\s+)?{lo}", low):
            return f"{lo}-01-01", ""
        if re.search(rf"(?:trước|before)\s+(?:năm\s+)?{lo}", low):
            return "", f"{lo - 1}-12-31"
        if re.search(rf"(?:sau|after)\s+(?:năm\s+)?{lo}", low):
            return f"{lo + 1}-01-01", ""
    return f"{lo}-01-01", f"{hi}-12-31"


class Linker:
    def __init__(self) -> None:
        pp.load_resources()
        self.nodes = {n["id"]: n for n in json.loads((GRAPH / "nodes.json").read_text(encoding="utf-8"))}
        with (GRAPH / "node_metrics.csv").open(encoding="utf-8") as f:
            self.rank = {r["id"]: float(r["pagerank"] or 0) for r in csv.DictReader(f)}
        self.edges = json.loads((GRAPH / "edges.json").read_text(encoding="utf-8"))
        self.today = max(x["date"] for e in self.edges for x in e["evidence"])
        self.led: dict[str, set[str]] = {}  # person -> countries / organizations they have led
        for e in self.edges:
            if e["type"] == "LEADER_OF":
                self.led.setdefault(e["source"], set()).add(e["target"])
        best = lambda qs: max(qs, key=lambda q: (self.rank.get(q, 0), self.nodes[q]["degree"], q))  # noqa: E731
        surname, plain = {}, {}
        for q, n in self.nodes.items():
            for name in {n["name"], n.get("name_vi") or ""} - {""}:
                key = strip_tones(pp.key_of(name))
                if len(key) >= 5:
                    plain.setdefault(key, set()).add(q)
            if n["label"] == "Person" and len(n["name"].split()) > 1:
                last = pp.vn_norm(n["name"].split()[-1])
                if len(last) >= 4:
                    surname.setdefault(last.lower(), set()).add(q)
        for alias, qids in pp.R["ci"].items():  # aliases without tone marks, for tone-less typing
            good = [q for q in qids if q in self.nodes]
            key = strip_tones(alias)
            if good and len(key) >= 6 and key not in _COMMON:
                plain.setdefault(key, set()).update(good)
        self.surname = {k: best(v) for k, v in surname.items()}
        self.plain = {k: best(v) for k, v in plain.items()}
        self.best = best
        # misspelled surnames ("Zelensky") are only matched to well-known people
        famous = sorted((q for q in self.nodes if self.nodes[q]["label"] == "Person"), key=lambda q: -self.rank.get(q, 0))[:150]
        self.famous = {k: q for k, q in self.surname.items() if q in set(famous) and len(k) >= 6}
        self.events = {strip_tones(n["name"]): q for q, n in self.nodes.items() if n["label"] == "Event"}

    def name(self, q: str) -> str:
        n = self.nodes[q]
        vi = n.get("name_vi") or ""
        if n["label"] == "Person" and strip_tones(vi) == vi.lower():  # keep "Tập Cận Bình", not "Vladimir Vladimirovich Putin"
            vi = ""
        return DISPLAY.get(q) or vi or n["name"]

    def _plain_matches(self, q: str, taken: list[Mention]) -> list[Mention]:
        toks, out, i = pp.tokens(q), [], 0
        low = [strip_tones(t.group()) for t in toks]
        while i < len(toks):
            for n in range(min(10, len(toks) - i), 0, -1):
                s, e = toks[i].start(), toks[i + n - 1].end()
                if any(s < m.end and m.start < e for m in taken):
                    continue
                key = " ".join(low[i:i + n])
                if key in self.plain and key not in _COMMON:
                    out.append(Mention(self.plain[key], q[s:e], s, e, "no-tone"))
                    i += n - 1
                    break
            i += 1
        return out

    def link(self, question: str) -> tuple[list[Mention], list[str]]:
        """-> (mentions in text order, names that were recognised but are not in the graph)."""
        q = pp.vn_norm(question).strip()
        q = _ROLE_WORDS.sub(lambda m: m[0][0].upper() + m[0][1:].lower(), q)
        lang = "vi" if re.search(r"[ăâđêôơưàáạảãèéẹẻẽìíịỉĩòóọỏõùúụủũỳýỵỷỹ]", q.lower()) else "en"
        date_from, date_to = parse_dates(q)
        as_of = date_to or self.today
        raw = pp.match_dict(q, {}, lang)
        missing, ments = [], []
        for m in raw:
            if m["text"].lower() == "anh" and _PRONOUN.match(q[m["end"]:]):
                continue
            good = [x for x in m["qids"] if x in self.nodes]
            if not good:
                missing.append(m["text"])
                continue
            ments.append({"qid": self.best(good), "start": m["start"], "end": m["end"], "text": m["text"], "via": "alias"})
        covered = lambda s, e: any(s < m["end"] and m["start"] < e for m in ments)  # noqa: E731
        for t in pp.tokens(q):  # surname only: "Macron", "Zelensky"
            low = t.group().lower()
            if covered(t.start(), t.end()) or not t.group()[0].isupper() or low in _COMMON:
                continue
            hit = self.surname.get(low)
            if not hit and len(low) >= 6 and (near := difflib.get_close_matches(low, self.famous, n=1, cutoff=0.86)):
                hit = self.famous[near[0]]
            if hit:
                ments.append({"qid": hit, "start": t.start(), "end": t.end(), "text": t.group(), "via": "surname"})
        for k, qid in sorted(((k, q) for k, q in _SHORT.items() if q in self.nodes), key=lambda x: -len(x[0])):  # lower-case country names
            for m in re.finditer(rf"(?<!\w){k}(?!\w)", q.lower()):
                if not covered(*m.span()):
                    ments.append({"qid": qid, "start": m.start(), "end": m.end(), "text": q[m.start():m.end()], "via": "lower"})
        for m in _AMBIGUOUS_ANH.finditer(q):
            if not covered(*m.span(1)):
                ments.append({"qid": "Q145", "start": m.start(1), "end": m.end(1), "text": m[1], "via": "lower"})
        for m in ments:  # "thượng đỉnh G20" / "G20 summit" is the Event node, not the organization
            if self.nodes[m["qid"]]["label"] == "Organization" and (
                    re.search(r"(?:hội nghị|thượng đỉnh)\s+$", q[:m["start"]], re.I) or re.match(r"\s+summit", q[m["end"]:], re.I)):
                m["qid"] = self.events.get(strip_tones(m["text"]) + " summit", m["qid"])
        ments.sort(key=lambda m: m["start"])
        pp.add_role_mentions(q, ments, lang, as_of)
        out = []
        for m in sorted(ments, key=lambda m: m["start"] - m["end"]):  # longest first; the role phrase replaces its country
            if m["qid"] in self.nodes and not any(m["start"] < o.end and o.start < m["end"] for o in out):
                out.append(Mention(m["qid"], q[m["start"]:m["end"]], m["start"], m["end"], m["via"]))
        out += self._plain_matches(q, out)
        out.sort(key=lambda m: m.start)
        seen, uniq = set(), []
        for m in out:
            if m.id not in seen:
                seen.add(m.id)
                uniq.append(m)
        missing = [t for t in missing if not any(t in m.text or strip_tones(t) in strip_tones(m.text) for m in uniq)]
        return uniq, missing
