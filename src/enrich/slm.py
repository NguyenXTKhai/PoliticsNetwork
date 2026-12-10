"""Enrichment step 3 - relation extraction with a small language model (<= 9B) on this machine.

Uses the same prompt, entity tables and validation rules as extract_rel.py, but calls the chatbot's local
model (src/chatbot/llm.py: Ollama, CHAT_MODEL, default qwen3.5:4b, thinking off, JSON output).

    python src/enrich/slm.py eval                       # SLM vs the 314 hand-labelled relations -> reports/slm_eval.json
    python src/enrich/slm.py verify                     # SLM as 3rd voter on ECONOMIC_AID / EXPELLED_DIPLOMAT
    python src/enrich/slm.py extract [-- --limit 40]          # new sentences (extract_rel.py options after --)

eval     For every labelled relation of reports/eval_sample.csv the SLM re-reads the sentence. Reports how often
         it reproduces correct / wrong relations, and the precision the graph would have if the SLM had to agree.
verify   Relations of the given types that the SLM does not reproduce are moved to "rejected"
         (reason "slm_disagree"); relations.jsonl is backed up to relations.before_slm.jsonl first.
extract  Runs extract_rel.py with the SLM as the only model: only sentences not yet in relations.jsonl
         (new crawl, Wikipedia, entities added by ner_model.py) are processed.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

from tqdm import tqdm

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
import extract_rel as X  # noqa: E402
from chatbot.llm import LLM  # noqa: E402

ROOT = SRC.parent
PROC, REP = ROOT / "data" / "processed", ROOT / "reports"
MAX_TOKENS = 1500  # JSON for a batch of 4 sentences
_llm: LLM | None = None


def slm_call(self, model: str, user: str) -> tuple[dict, str]:
    """Replaces Extractor.call: same system prompt, answered by the local SLM."""
    global _llm
    _llm = _llm or LLM()
    text = _llm.chat([{"role": "system", "content": X.SYSTEM}, {"role": "user", "content": user}], "json", MAX_TOKENS)
    try:
        return X.parse_json(text), _llm.model
    except json.JSONDecodeError:
        return {"results": []}, _llm.model  # a malformed answer = no relation, like an empty one


X.Extractor.call = slm_call


def key(rel: str, s: str, t: str) -> tuple:
    return (rel, *sorted((s, t))) if rel in X.SYMMETRIC else (rel, s, t)


def sentences(sids: set[str]) -> dict[str, dict]:
    out = {}
    if (PROC / "sentences.jsonl").exists():
        for line in (PROC / "sentences.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            if r["sid"] in sids:
                out[r["sid"]] = r
        return out
    # fresh clone without data/raw: the text is in relations.jsonl, the entities in entity_links.jsonl.gz
    import gzip
    import preprocess as P
    P.load_resources()
    for line in (PROC / "relations.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        if r["sid"] in sids:
            out[r["sid"]] = {k: r[k] for k in ("sid", "url", "source", "lang", "date", "sentence", "triggers")}
    with gzip.open(PROC / "entity_links.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["sid"] in out:
                out[r["sid"]]["entities"] = [{**e, "name": P.R["ename"].get(e["qid"], "")} for e in r["entities"]]
    return {k: v for k, v in out.items() if "entities" in v}


def run_slm(rows: list[dict], batch: int, min_conf: float) -> dict[str, set[tuple]]:
    """sid -> relation keys the SLM extracts (after the usual validation rules)."""
    ex, out = X.Extractor([LLM().model], min_conf), {}
    for i in tqdm(range(0, len(rows), batch), desc=f"SLM {LLM().model}"):
        for rec in ex.run(rows[i:i + batch]):
            out[rec["sid"]] = {key(x["relation"], x["source"], x["target"]) for x in rec["relations"]}
    return out


def gold_label(r: dict) -> int:
    """Same rule as evaluate.py: annotator A or B; a disagreement counts as wrong unless the note says ok."""
    la, lb = r["label_a"].strip(), r["label_b"].strip()
    if la and lb and la != lb:
        return 1 if r["note"].strip().lower().startswith("ok") else 0
    return int(la or lb)


def qid(cell: str) -> str:
    return cell.rsplit("(", 1)[-1].rstrip(")")


def evaluate(batch: int, min_conf: float) -> None:
    rows = [r for r in csv.DictReader((REP / "eval_sample.csv").open(encoding="utf-8-sig"))
            if r["label_a"].strip() or r["label_b"].strip()]
    sents = sentences({r["eid"].split("#")[0] for r in rows})
    found = run_slm(list(sents.values()), batch, min_conf)
    per = defaultdict(lambda: {"n": 0, "correct": 0, "slm_kept": 0, "slm_kept_correct": 0})
    for r in rows:
        sid = r["eid"].split("#")[0]
        if sid not in sents:
            continue
        g, agree = gold_label(r), key(r["relation"], qid(r["source"]), qid(r["target"])) in found.get(sid, set())
        for k in (r["relation"], "ALL"):
            d = per[k]
            d["n"] += 1
            d["correct"] += g
            d["slm_kept"] += agree
            d["slm_kept_correct"] += agree and g
    res = {"model": LLM().model, "relations": {}}
    for k, d in sorted(per.items()):
        res["relations"][k] = {
            **d,
            "precision_llm_ensemble": round(d["correct"] / d["n"], 4),
            "precision_with_slm_vote": round(d["slm_kept_correct"] / d["slm_kept"], 4) if d["slm_kept"] else None,
            "correct_kept_by_slm": round(d["slm_kept_correct"] / d["correct"], 4) if d["correct"] else None,
            "wrong_removed_by_slm": round(1 - (d["slm_kept"] - d["slm_kept_correct"]) / (d["n"] - d["correct"]), 4)
            if d["n"] > d["correct"] else None,
        }
    REP.mkdir(exist_ok=True)
    (REP / "slm_eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res["relations"]["ALL"], indent=1))
    print("-> reports/slm_eval.json")


def verify(types: list[str], batch: int, min_conf: float) -> None:
    path = PROC / "relations.jsonl"
    recs = [json.loads(line) for line in path.open(encoding="utf-8")]
    latest = {r["sid"]: i for i, r in enumerate(recs)}  # build_graph uses the latest record of a sentence
    todo = {r["sid"] for i, r in enumerate(recs) if latest[r["sid"]] == i and any(x["relation"] in types for x in r["relations"])}
    found = run_slm(list(sentences(todo).values()), batch, min_conf)
    model, kept, dropped = LLM().model, 0, 0
    for i, r in enumerate(recs):
        if r["sid"] not in found or latest[r["sid"]] != i:
            continue
        keep = []
        for x in r["relations"]:
            if x["relation"] not in types or key(x["relation"], x["source"], x["target"]) in found[r["sid"]]:
                keep.append(x)
                kept += x["relation"] in types
            else:
                r["rejected"].append({**x, "model": model, "reason": "slm_disagree"})
                dropped += 1
        r["relations"] = keep
        r["models"] = [*r["models"], model]
    shutil.copy(path, PROC / "relations.before_slm.jsonl")
    with path.open("w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in recs)
    print(f"{len(found)} sentences re-read: {kept} {'/'.join(types)} relations confirmed, {dropped} moved to rejected "
          f"(backup: data/processed/relations.before_slm.jsonl). Run build_graph.py next.")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "extract":
        rest = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        sys.argv = ["extract_rel.py", "--models", LLM().model, "--batch", "4", "--workers", "1", *rest]
        X.main()
        return
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("eval")
    v = sub.add_parser("verify")
    v.add_argument("--types", nargs="+", default=["ECONOMIC_AID", "EXPELLED_DIPLOMAT"])
    for p in (e, v):
        p.add_argument("--batch", type=int, default=4)
        p.add_argument("--min-conf", type=float, default=0.7)
    sub.add_parser("extract", help="extract_rel.py options after --")
    a = ap.parse_args()
    if a.cmd == "eval":
        evaluate(a.batch, a.min_conf)
    else:
        verify(a.types, a.batch, a.min_conf)


if __name__ == "__main__":
    main()
