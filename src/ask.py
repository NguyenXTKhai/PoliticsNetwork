"""Step 8 - Ask the diplomatic knowledge graph a question (GraphRAG: Neo4j + a <= 9B model, see src/chatbot/).

Usage:
    python src/ask.py "Nước nào vừa trừng phạt Nga vừa viện trợ quân sự cho Ukraine?"
    python src/ask.py                  # interactive
    python src/ask.py --no-llm "..."   # keyword planner and template answers only
    python src/ask.py --verbose "..."  # also print the plan and the Cypher of every hop
"""
from __future__ import annotations

import argparse
import json
import sys

from chatbot.engine import Chatbot


def show(r: dict, verbose: bool) -> None:
    print("\n" + r["answer"] + "\n" + (f"\n{r['details']}\n" if r["details"] else ""))
    for f in r["facts"]:
        for x in f["evidence"][:1]:
            print(f"  [{f['no']}] {x['date']} {x['sentence'][:160]}\n      {x['url']}")
    print(f"\nthực thể: {', '.join(e['name'] for e in r['entities']) or '-'} | kế hoạch: {r['planner']} {r['planner_note']} | "
          f"viết: {r['writer']} | {r['seconds']}")
    if verbose:
        print(json.dumps(r["plan"], ensure_ascii=False))
        for s in r["steps"]:
            print(f"\n-- {s['title']} ({s['rows']} dòng)\n{s['query']}\n   {s['params']}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="?")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    bot = Chatbot(use_llm=not args.no_llm)
    if not args.no_llm and not bot.has_llm:
        print(f"(model {bot.llm.model} is not available at {bot.llm.base}: using the keyword planner and template answers)")
    if args.question:
        return show(bot.ask(args.question), args.verbose)
    while q := input("\nCâu hỏi (Enter để thoát): ").strip():
        show(bot.ask(q), args.verbose)


if __name__ == "__main__":
    main()
