"""Re-link the already extracted sentences with the extended alias table and extract the missing relations
with the local SLM, without the crawled articles (data/raw/) or sentences.jsonl.

The English news were linked without "China", "Beijing" and the 4-letter country names (Iraq, Cuba, ...), see
manual_aliases.csv. The text of every extracted sentence is in relations.jsonl, so those sentences can be linked
again here; only the newly linked countries (--qids) are added, so nothing else in the graph changes.

    python src/enrich/relink.py link              # -> entity_links.jsonl.gz + data/processed/relink_todo.jsonl
    python src/enrich/relink.py extract           # SLM on those sentences; keeps only relations of a new entity,
                                                  #   appended to relations.jsonl (backup relations.before_relink.jsonl)
    python src/enrich/relink.py sample --n 40     # -> reports/eval_relink_sample.csv (fill label_a, then
                                                  #   python src/evaluate.py score --file reports/eval_relink_sample.csv)

Sentences that never became candidates (China + only one other entity) need data/raw/ and preprocess.py.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import random
import shutil
import sys
from collections import Counter
from pathlib import Path

from tqdm import tqdm

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(SRC / "enrich"))
import preprocess as P  # noqa: E402

ROOT = SRC.parent
PROC, REP = ROOT / "data" / "processed", ROOT / "reports"
LINKS, TODO = PROC / "entity_links.jsonl.gz", PROC / "relink_todo.jsonl"
RELS = PROC / "relations.jsonl"
NEW_QIDS = ["Q148", "Q796", "Q241", "Q419", "Q819", "Q842", "Q712", "Q657", "Q912", "Q945"]
BY = "relink"  # marks the relations added here


def latest() -> dict[str, dict]:
    out = {}
    with RELS.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            out[r["sid"]] = r
    return out


def new_mentions(r: dict, old: set[str], qids: set[str]) -> list[dict]:
    """Mentions of the countries in qids that the current dictionary finds and the old links lack."""
    ments = P.match_dict(r["sentence"], {}, r["lang"])
    for m in ments:
        m["qid"] = P.disambiguate(m, r["date"])
    return [m for m in ments if m["qid"] in qids and m["qid"] not in old]


def link(qids: set[str]) -> None:
    P.load_resources()
    texts = latest()
    with gzip.open(LINKS, "rt", encoding="utf-8") as f:
        links = [json.loads(line) for line in f]
    todo, per = [], Counter()
    for rec in tqdm(links, desc="re-link"):
        r = texts.get(rec["sid"])
        if not r:
            continue
        old = {e["qid"] for e in rec["entities"]}
        add = new_mentions(r, old, qids)
        if not add:
            continue
        for m in add:
            rec["entities"].append({"qid": m["qid"], "type": P.R["etype"].get(m["qid"], ""), "via": m["via"], "text": m["text"]})
            per[P.R["ename"].get(m["qid"], m["qid"])] += 1
        todo.append({**{k: r[k] for k in ("sid", "url", "source", "lang", "date", "sentence", "triggers")},
                     "entities": [{**e, "name": P.R["ename"].get(e["qid"], "")} for e in rec["entities"]],
                     "new": sorted({m["qid"] for m in add})})
    with gzip.open(LINKS, "wt", encoding="utf-8") as g:
        for rec in links:
            g.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with TODO.open("w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in todo)
    print(f"{len(todo)} sentences gain an entity: {dict(per.most_common())}\n-> {LINKS.name}, {TODO.name}")


def merge(old: dict, found: list[dict], new: set[str], model: str) -> dict:
    """Old record + the relations of a newly linked entity that the SLM found (old relations keep their index)."""
    have = {(x["relation"], x["source"], x["target"]) for x in old["relations"]}
    add = [{**x, "by": BY, "model": model} for x in found
           if {x["source"], x["target"]} & new and (x["relation"], x["source"], x["target"]) not in have]
    return {**old, "relations": old["relations"] + add, "relinked": sorted(new)}


def extract(batch: int, min_conf: float, limit: int | None) -> None:
    import slm as S  # noqa: E402 - patches Extractor.call with the local SLM
    rows = [json.loads(line) for line in TODO.open(encoding="utf-8")]
    done = {sid for sid, r in latest().items() if r.get("relinked")}
    rows = [r for r in rows if r["sid"] not in done][:limit]
    if not rows:
        print("nothing to do")
        return
    shutil.copy(RELS, PROC / "relations.before_relink.jsonl")
    ex, olds, n = S.X.Extractor([S.LLM().model], min_conf), latest(), 0
    with RELS.open("a", encoding="utf-8") as f:
        for i in tqdm(range(0, len(rows), batch), desc=f"SLM {S.LLM().model}"):
            part = rows[i:i + batch]
            for r, rec in zip(part, ex.run(part)):
                out = merge(olds[r["sid"]], rec["relations"], set(r["new"]), S.LLM().model)
                n += len(out["relations"]) - len(olds[r["sid"]]["relations"])
                f.write(json.dumps(out, ensure_ascii=False) + "\n")
            f.flush()
    print(f"+{n} relations of newly linked entities -> {RELS.name} (backup relations.before_relink.jsonl)")


def sample(n: int, seed: int) -> None:
    import evaluate as E  # noqa: E402
    nm, items = E.names(), []
    for r in latest().values():
        items += [(r, x, i) for i, x in enumerate(r["relations"]) if x.get("by") == BY and x["confidence"] >= 0.7]
    rows = [{"eid": f"{r['sid']}#{i}", "relation": x["relation"],
             "source": f"{nm.get(x['source'], x['source'])} ({x['source']})",
             "target": f"{nm.get(x['target'], x['target'])} ({x['target']})",
             "sentence": r["sentence"], "lang": r["lang"], "date": r["date"], "url": r["url"],
             "models": x["model"], "confidence": x["confidence"], "label_a": "", "label_b": "", "note": ""}
            for r, x, i in random.Random(seed).sample(items, min(n, len(items)))]
    out = REP / "eval_relink_sample.csv"
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, E.FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} of {len(items)} added relations -> {out.relative_to(ROOT)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("link").add_argument("--qids", nargs="+", default=NEW_QIDS)
    e = sub.add_parser("extract")
    e.add_argument("--batch", type=int, default=4)
    e.add_argument("--min-conf", type=float, default=0.7)
    e.add_argument("--limit", type=int)
    s = sub.add_parser("sample")
    s.add_argument("--n", type=int, default=40)
    s.add_argument("--seed", type=int, default=2026)
    a = ap.parse_args()
    if a.cmd == "link":
        link(set(a.qids))
    elif a.cmd == "extract":
        extract(a.batch, a.min_conf, a.limit)
    else:
        sample(a.n, a.seed)


if __name__ == "__main__":
    main()
