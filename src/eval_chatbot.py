"""Step 9 - Evaluate the question understanding of the chatbot on data/eval/chatbot_questions.jsonl.

Every question has hand-written gold entities, dates and a gold plan. The gold plan is executed on the graph, and the
answer set of the predicted plan is compared with it. This measures whether the right query is run; it does not measure
whether the graph itself is correct (that is src/evaluate.py).

Usage:
    python src/eval_chatbot.py                 # keyword planner, plus the model if it is available
    python src/eval_chatbot.py --answers       # also let the model write the answers and count rejected ones
    python src/eval_chatbot.py --split test --english   # the test questions translated to English, same gold plans
    python src/eval_chatbot.py --gold-answers  # end to end: the answers the chatbot returns against gold answers
                                               # computed without the chatbot (src/eval_gold.py)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from chatbot.engine import CITE, Chatbot, sentences
from chatbot.plan import Plan, rule_plan, time_range

ROOT = Path(__file__).resolve().parents[1]


def answer_set(bot: Chatbot, plan: Plan, ents: list[str], dates: tuple[str, str]) -> set:
    if plan.intent == "none":
        return {"none"}
    if plan.intent in ("profile", "community", "between", "path"):  # fully determined by intent and entities
        return {(plan.intent, *sorted(ents[int(e[1:]) - 1] for e in plan.entities))}
    res = bot.graph.execute(plan, ents, *dates)
    return {r["id"] for r in res.table} if plan.intent == "rank" else {a["id"] for a in res.answers}


def f1(gold: set, pred: set) -> float:
    if not gold and not pred:
        return 1.0
    return 2 * len(gold & pred) / (len(gold) + len(pred))


def predicted(r: dict, metric: str) -> list[str]:
    """Node ids the chatbot answered: the answer list, the ranking table, or the nodes of its first path."""
    if metric == "path":
        return r["answers"][0]["id"].split("|") if r["answers"] else []
    return [a["id"] for a in r["answers"]] or [t["id"] for t in r["table"] if "id" in t]


def score(q: dict, got: list[str]) -> float:
    """recall of the gold answers; a path counts when it is as short as the gold one and passes only gold nodes."""
    if q["metric"] == "path":
        return float(len(got) - 1 == q["hops"] and set(got[1:-1]) <= set(q["gold"]))
    return len(set(q["gold"]) & set(got)) / len(q["gold"])


def gold_answers(bot: Chatbot, by_name: dict) -> None:
    qs = [json.loads(x) for x in (ROOT / "data/eval/chatbot_gold_answers.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = []
    for q in qs:
        r = bot.ask(q["question"])
        got, linked = predicted(r, q["metric"]), {e["id"] for e in r["entities"]}
        rows.append({"id": q["id"], "kind": q["kind"], "question": q["question"], "score": round(score(q, got), 3),
                     "entities_ok": {by_name[n][0] for n in q["entities"]} <= linked, "planner": r["planner"],
                     "writer": r["writer"], "seconds": round(sum(r["seconds"].values()), 1),
                     "gold": q["gold_names"], "answered": [bot.lk.name(x) for x in got[:10]]})
        print(f"{q['id']:>4} {q['kind']:<12} {rows[-1]['score']:.2f} {r['planner']:<5} {q['question']}")
    kinds = list(dict.fromkeys(r["kind"] for r in rows))
    mean = lambda rs, k: sum(r[k] for r in rs) / len(rs)  # noqa: E731
    model = bot.llm.model if bot.has_llm else "none (keyword planner only)"
    md = ["# Chatbot: end-to-end answers", "",
          f"{len(rows)} questions, model: {model}. Gold answers computed from data/graph/edges.json without the chatbot "
          f"(src/eval_gold.py). Score = share of the strongest gold answers (top 5, rankings top 3) found in the chatbot's "
          f"answer list; a path scores 1 if it is as short as the shortest one and passes only nodes of shortest paths.", "",
          "| Kind | n | score | entities linked | planned by the model |", "|---|---|---|---|---|"]
    for k in ["all"] + kinds:
        rs = rows if k == "all" else [r for r in rows if r["kind"] == k]
        md.append(f"| {k} | {len(rs)} | {mean(rs, 'score'):.0%} | {mean(rs, 'entities_ok'):.0%} | "
                  f"{sum(r['planner'] == 'llm' for r in rs) / len(rs):.0%} |")
    md += ["", "| # | Question | Score | Gold | Chatbot |", "|---|---|---|---|---|"]
    md += [f"| {r['id']} | {r['question']} | {r['score']:.2f} | {', '.join(r['gold'])} | {', '.join(r['answered'][:6])} |" for r in rows]
    (ROOT / "reports" / "chatbot_eval_gold.json").write_text(json.dumps({"model": model, "rows": rows}, ensure_ascii=False, indent=1),
                                                             encoding="utf-8")
    (ROOT / "reports" / "chatbot_eval_gold.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[2:5 + len(kinds) + 2]))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true")
    ap.add_argument("--loose", action="store_true", help="with --answers: keep uncited sentences, as before 6 December 2026")
    ap.add_argument("--split", choices=["dev", "test"], default="dev", help="dev: used to tune the prompt; test: held out")
    ap.add_argument("--english", action="store_true",
                    help="ask the English translations in data/eval/chatbot_questions_en.jsonl (only questions that have one)")
    ap.add_argument("--gold-answers", action="store_true", help="end to end on data/eval/chatbot_gold_answers.jsonl")
    args = ap.parse_args()
    bot = Chatbot()
    bot.strict = not args.loose
    by_name = defaultdict(list)
    for q, n in bot.lk.nodes.items():
        by_name[n["name"]].append(q)
    if args.gold_answers:
        return gold_answers(bot, by_name)
    qs = [json.loads(x) for x in (ROOT / "data/eval/chatbot_questions.jsonl").read_text(encoding="utf-8").splitlines()]
    qs = [q for q in qs if q["split"] == args.split]
    if args.english:
        en = {r["id"]: r["question"] for r in map(json.loads, (ROOT / "data/eval/chatbot_questions_en.jsonl").read_text(encoding="utf-8").splitlines())}
        qs = [q | {"question": en[q["id"]]} for q in qs if q["id"] in en]
        assert qs, f"no English translations for the {args.split} split"
    systems = ["rules"] + (["llm"] if bot.has_llm else [])
    rows = []
    for q in qs:
        assert all(len(by_name[n]) == 1 for n in q["entities"]), (q["id"], [(n, by_name[n]) for n in q["entities"]])
        gold_ents = [by_name[n][0] for n in q["entities"]]
        gold = answer_set(bot, Plan(**q["plan"]), gold_ents, (q["from"], q["to"]))
        ments, _ = bot.lk.link(q["question"])
        ents, dates = [m.id for m in ments], time_range(q["question"])
        row = {"id": q["id"], "kind": q["kind"], "question": q["question"], "gold_answers": len(gold),
               "entities_ok": set(ents) == set(gold_ents), "dates_ok": dates == (q["from"], q["to"])}
        for s in systems:
            plan, used, why = (rule_plan(q["question"], ments, bot.lk), "rules", "") if s == "rules" else bot.plan(q["question"], ments)
            pred = answer_set(bot, plan, ents, dates)
            row[s] = {"intent_ok": plan.intent == q["plan"]["intent"], "f1": round(f1(gold, pred), 3), "exact": pred == gold,
                      "used": used, "why": why, "plan": plan.model_dump(exclude_defaults=True)}
        if args.answers and bot.has_llm:
            r = bot.ask(q["question"])
            said = r["answer"].split("\nVí dụ: ", 1)[-1] if r["writer"] == "llm" else ""  # the lead of a chain answer comes from the graph
            row.update(writer=r["writer"], answer=r["answer"], sentences=len(sentences(said)), uncited=sum(not CITE.search(x) for x in sentences(said)))
        rows.append(row)
        print(f"{q['id']:>2} {q['kind']:<14} " + "  ".join(f"{s}: F1 {row[s]['f1']:.2f}" for s in systems)
              + ("" if row["entities_ok"] else "  [entities wrong]") + ("" if row["dates_ok"] else "  [dates wrong]") + f"  {q['question']}")

    kinds = list(dict.fromkeys(r["kind"] for r in rows))
    out = {"model": bot.llm.model if bot.has_llm else None, "questions": len(rows),
           "entity_linking_accuracy": round(sum(r["entities_ok"] for r in rows) / len(rows), 3),
           "date_accuracy": round(sum(r["dates_ok"] for r in rows) / len(rows), 3), "systems": {}}
    for s in systems:
        agg = lambda rs: {"n": len(rs), "intent": round(sum(r[s]["intent_ok"] for r in rs) / len(rs), 3),  # noqa: E731
                          "exact": round(sum(r[s]["exact"] for r in rs) / len(rs), 3), "f1": round(sum(r[s]["f1"] for r in rs) / len(rs), 3)}
        out["systems"][s] = {"all": agg(rows), **{k: agg([r for r in rows if r["kind"] == k]) for k in kinds}}
        if s == "llm":
            out["systems"][s]["fallbacks_to_rules"] = sum(r[s]["used"] == "rules" for r in rows)
    if args.answers and bot.has_llm:
        out["answers_written_by_model"] = sum(r["writer"] == "llm" for r in rows)
        out["model_sentences"] = sum(r["sentences"] for r in rows)
        out["uncited_sentences"] = sum(r["uncited"] for r in rows)
    name = f"chatbot_eval_{args.split}" + ("_en" if args.english else "") + ("_loose" if args.loose else "")
    (ROOT / "reports" / f"{name}.json").write_text(json.dumps(out | {"rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    md = ["# Chatbot: question understanding", "", f"{args.split} split{' (English translations)' if args.english else ''}, {len(rows)} questions, model: {out['model'] or 'none (keyword planner only)'}. "
          f"Entity linking {out['entity_linking_accuracy']:.0%}, dates {out['date_accuracy']:.0%}. Exact = same answer set as the gold plan.", "",
          "| Kind | n | " + " | ".join(f"{s} exact | {s} F1" for s in systems) + " |", "|---|---|" + "---|---|" * len(systems)]
    for k in ["all"] + kinds:
        md.append(f"| {k} | {out['systems']['rules'][k]['n']} | " + " | ".join(
            f"{out['systems'][s][k]['exact']:.0%} | {out['systems'][s][k]['f1']:.2f}" for s in systems) + " |")
    if "uncited_sentences" in out:
        md += ["", f"Answers written by the model: {out['answers_written_by_model']} / {len(rows)}; "
               f"sentences without a citation: {out['uncited_sentences']} of {out['model_sentences']}."]
    (ROOT / "reports" / f"{name}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[2:]))


if __name__ == "__main__":
    main()
