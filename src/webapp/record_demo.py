"""Records the answers to the demo questions, so that `server.py --demo` can replay them at once.

The answers are made by the real pipeline (model, graph, checks) on this machine; the page marks a replayed answer with the
date it was recorded. Run it again after the graph or the chatbot changes.

Usage:
    python src/webapp/record_demo.py                       # questions in data/demo/questions.txt
    python src/webapp/record_demo.py "Câu hỏi?" ...        # add or re-record single questions
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chatbot.engine import Chatbot  # noqa: E402
from webapp.server import DEMO, demo_key  # noqa: E402

QUESTIONS = DEMO.parent / "questions.txt"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("questions", nargs="*", help=f"default: every line of {QUESTIONS.name}")
    args = ap.parse_args()
    qs = args.questions or [x.strip() for x in QUESTIONS.read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
    bot = Chatbot()
    if not bot.has_llm:
        sys.exit("Không thấy mô hình: bật Ollama (docker compose --profile chatbot up -d) rồi chạy lại.")
    saved = json.loads(DEMO.read_text(encoding="utf-8")) if DEMO.exists() and args.questions else {}
    for q in qs:
        events = [json.loads(json.dumps({"stage": s, "data": r}, ensure_ascii=False)) for s, r in bot.stream(q)]  # r changes: copy each stage
        r = events[-1]["data"]
        saved[demo_key(q)] = {"date": date.today().isoformat(), "events": events}
        t = sum(r["seconds"].values())
        print(f"{t:5.1f} s  {r['planner']}/{r['writer']:<10.10}  {len(r['answers']) or len(r['table']):>3} kết quả  {q}")
    DEMO.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    print(f"Đã lưu {len(saved)} câu vào {DEMO.relative_to(DEMO.parents[2])}")


if __name__ == "__main__":
    main()
