"""Entity linking for chat questions, reusing the alias dictionaries and matcher of src/preprocess.py.

Differences from the news pipeline: only nodes that are in the graph are kept, a long alias may be typed
in lower case ("putin", "liên hợp quốc"), and role mentions ("Tổng thống Mỹ") resolve to today's holder.
"""
from __future__ import annotations

import json
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import preprocess as pp  # noqa: E402

NODES = {n["id"]: n for n in json.loads((ROOT / "data" / "graph" / "nodes.json").read_text(encoding="utf-8"))}
_ready = False


def _load() -> None:
    global _ready
    if _ready:
        return
    pp.load_resources()
    # keep graph nodes only, so a common word cannot link to one of the 18k Wikidata office holders
    for key in ("ci", "cs"):
        pp.R[key] = {k: [q for q in v if q in NODES] for k, v in pp.R[key].items()}
        pp.R[key] = {k: v for k, v in pp.R[key].items() if v}
    # Agreement / Event nodes are not in the Wikidata aliases: index their names
    for q, n in NODES.items():
        if n["label"] in ("Agreement", "Event"):
            k = pp.key_of(n["name"])
            if len(k) > 4:
                pp.R["ci"].setdefault(k, []).append(q)
    # bare surnames ("Zelenskyy", "Macron") of graph persons; ASCII only, because Vietnamese given
    # names are common words ("Chính", "Lâm")
    surnames: dict[str, list[str]] = {}
    for q, n in NODES.items():
        last = pp.key_of(n["name"]).split()[-1:] if n["label"] == "Person" else []
        if last and len(last[0]) >= 4 and last[0].isascii() and last[0].isalpha():
            surnames.setdefault(last[0], []).append(q)
    for k, qs in surnames.items():
        if k not in pp.R["ci"] and len(qs) == 1:
            pp.R["ci"][k] = qs
    pp.R["ci_first"] = {k.split()[0] for k in pp.R["ci"]}
    pp.R["cs_first"] = {k.split()[0] for k in pp.R["cs"]}
    _ready = True


def link(question: str, today: str | None = None) -> list[dict]:
    """[{id, name, label, text}] in order of appearance, de-duplicated."""
    _load()
    today = today or date.today().isoformat()
    q = pp.vn_norm(question)
    lang = "vi" if any(ord(c) > 0x7F for c in q) else "en"
    # the proper-noun check of match_dict needs a capital: retry the lower-cased tokens capitalized
    ments = pp.match_dict(q, {}, lang) or pp.match_dict(_titlecase(q), {}, lang)
    have = {(m["start"], m["end"]) for m in ments}
    ments += [m for m in pp.match_dict(_titlecase(q), {}, lang) if (m["start"], m["end"]) not in have
              and not any(m["start"] < e and s < m["end"] for s, e in have)]
    for m in ments:
        # ambiguous alias: person in office today, else the best-connected node
        qids = sorted(m.pop("qids"), key=lambda x: -NODES[x].get("degree", 0))
        m["qid"] = pp.disambiguate({"qids": qids}, today)
    # role regexes are written un-normalized ("Ngoại"); vn_norm keeps the length, so offsets still match
    pp.add_role_mentions(unicodedata.normalize("NFC", question), ments, lang, today)
    # a role mention ("Tổng thống Mỹ") adds the person; keep the country too
    out, seen = [], set()
    for m in sorted(ments, key=lambda m: m["start"]):
        if m["qid"] in NODES and m["qid"] not in seen:
            seen.add(m["qid"])
            n = NODES[m["qid"]]
            out.append({"id": n["id"], "name": n["name"], "label": n["label"], "text": m["text"]})
    return out


def _titlecase(text: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in text.split(" "))


if __name__ == "__main__":
    for line in sys.argv[1:] or ["Tổng thống Mỹ đã gặp những ai?", "putin và tập cận bình ký những thỏa thuận gì",
                                 "Which countries sanctioned Russia and gave military aid to Ukraine?"]:
        print(line, "->", [(e["name"], e["label"], e["text"]) for e in link(line)])
