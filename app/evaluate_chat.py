"""Evaluate the chatbot on app/eval_questions.json (31 questions: 1-hop, 2-hop, 3-hop, path, aggregate, temporal).

Gold answers were computed from data/graph/edges.json (gold_cypher documents the same query).
Per question:
  link    share of the question's gold entities found by the entity linker
  cypher  share of the gold answers (top 5) returned by the generated Cypher
  answer  share of the gold answers (top 5) named in the final answer
  ("any" questions, i.e. paths: 1 if at least one valid intermediate node is named)

Usage:  python app/evaluate_chat.py [--limit 5]   ->   reports/chatbot_eval.json, reports/chatbot_eval.md
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import linker  # noqa: E402
import rag  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def mentioned(text: str) -> set[str]:
    """Entity ids named in a text: linker plus exact English / Vietnamese names (Agreement / Event names)."""
    low = text.lower()
    ids = {e["id"] for e in linker.link(text)}
    return ids | {i for i, n in linker.NODES.items()
                  if len(n["name"]) > 3 and (n["name"].lower() in low or (n.get("name_vi") or "#").lower() in low)}


def score(gold: list[str], got: set[str], metric: str) -> float:
    hit = len(set(gold) & got)
    return float(hit > 0) if metric == "any" else hit / len(gold)


def evaluate(questions: list[dict]) -> dict:
    rows = []
    for q in questions:
        t0 = time.time()
        try:
            res = rag.answer(q["question"])
            err = res["cypher_error"]
        except Exception as e:  # noqa: BLE001  keep going, count it as a miss
            res, err = None, f"{type(e).__name__}: {e}"
        linked = {e["id"] for e in res["entities"]} if res else set()
        rows.append({
            "id": q["id"], "kind": q["kind"], "question": q["question"],
            "link": score(q["entities"], linked, "recall") if q["entities"] else None,
            "cypher_ok": bool(res and not err and res["rows"]),
            "cypher": score(q["gold"], set(rag._ids_in_rows(res["rows"])) if res else set(), q["metric"]),
            "answer": score(q["gold"], mentioned(res["answer"]) if res else set(), q["metric"]),
            "seconds": round(time.time() - t0, 1), "error": err,
            "generated_cypher": res["cypher"] if res else None, "answer_text": res["answer"] if res else None,
        })
        r = rows[-1]
        print(f"[{q['id']:>2}] {q['kind']:<13} link={r['link']} cypher={r['cypher']:.2f} answer={r['answer']:.2f} "
              f"{r['seconds']}s  {q['question'][:60]}", flush=True)

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 3) if xs else None

    by_kind = defaultdict(list)
    for r in rows:
        by_kind[r["kind"].split("(")[0]].append(r)
    summary = {k: {"n": len(v), "link": mean(r["link"] for r in v), "cypher_ok": mean(r["cypher_ok"] for r in v),
                   "cypher": mean(r["cypher"] for r in v), "answer": mean(r["answer"] for r in v),
                   "seconds": mean(r["seconds"] for r in v)} for k, v in by_kind.items()}
    summary["ALL"] = {"n": len(rows), "link": mean(r["link"] for r in rows), "cypher_ok": mean(r["cypher_ok"] for r in rows),
                      "cypher": mean(r["cypher"] for r in rows), "answer": mean(r["answer"] for r in rows),
                      "seconds": mean(r["seconds"] for r in rows)}
    return {"model": rag.llm.MODEL, "summary": summary, "questions": rows}


def write(report: dict) -> None:
    out = ROOT / "reports"
    (out / "chatbot_eval.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# Chatbot evaluation ({report['model']})", "",
             "| Question type | n | Entity linking | Cypher ran with rows | Cypher recall | Answer recall | Avg seconds |",
             "|---|---|---|---|---|---|---|"]
    for k, s in report["summary"].items():
        lines.append(f"| {'**ALL**' if k == 'ALL' else k} | {s['n']} | {s['link']} | {s['cypher_ok']} | {s['cypher']} | {s['answer']} | {s['seconds']} |")
    lines += ["", "| # | Type | Question | Cypher | Answer |", "|---|---|---|---|---|"]
    lines += [f"| {r['id']} | {r['kind']} | {r['question']} | {r['cypher']:.2f} | {r['answer']:.2f} |" for r in report["questions"]]
    (out / "chatbot_eval.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:4 + len(report["summary"])]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    qs = json.loads((ROOT / "app" / "eval_questions.json").read_text(encoding="utf-8"))
    write(evaluate(qs[:a.limit] if a.limit else qs))
