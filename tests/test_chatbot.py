"""Offline tests of the chatbot: entity linking, Cypher guard, GraphRAG pipeline and web API.

Neo4j and the LLM are replaced by tests/fake_backend.py.   Run:  python -m pytest tests -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tests")]

import fake_backend as fb  # noqa: E402
import graph  # noqa: E402
import linker  # noqa: E402
import rag  # noqa: E402


@pytest.fixture
def fake(monkeypatch):
    for name in ("neighborhood", "paths", "edges_among", "ego", "overview"):
        monkeypatch.setattr(graph, name, getattr(fb, name))
    monkeypatch.setattr(graph, "profile", lambda eid: fb.make_profile(eid, graph.DIPLO))
    monkeypatch.setattr(graph, "run_generated", lambda c, limit=50: [{"name": "Russia"}])
    llm = fb.FakeLLM()
    monkeypatch.setattr(rag, "llm", llm)
    monkeypatch.setattr(rag, "_index", False)  # no vector index offline
    return llm


@pytest.mark.parametrize("q, expected", [
    ("Tổng thống Mỹ đã gặp những ai?", {"United States"}),
    ("putin và tập cận bình ký những thỏa thuận gì", {"Vladimir Putin", "Xi Jinping"}),
    ("Ngoại trưởng Nga gặp Ngoại trưởng Mỹ", {"Russia", "United States", "Sergey Lavrov"}),
    ("Which countries sanctioned Russia and gave military aid to Ukraine?", {"Russia", "Ukraine"}),
    ("liên hợp quốc lên án ai", {"United Nations"}),
    ("who attended the World Economic Forum", {"World Economic Forum"}),
])
def test_linker(q, expected):
    names = {e["name"] for e in linker.link(q, today="2026-12-10")}
    assert expected <= names, names


@pytest.mark.parametrize("cypher", [
    "MATCH (n) DETACH DELETE n",
    "MATCH (n) SET n.x = 1 RETURN n",
    "CALL dbms.components()",
    "LOAD CSV FROM 'file:///etc/passwd' AS l RETURN l",
    "MATCH (n) RETURN n; MATCH (m) DELETE m",
])
def test_unsafe_cypher_rejected(cypher):
    with pytest.raises(ValueError):
        graph.run_generated(cypher)


def test_safe_words_inside_strings_allowed(monkeypatch):
    monkeypatch.setattr(graph, "read", lambda c, **p: [{"name": "x", "evidence": "[...]"}])
    assert graph.run_generated("MATCH (n {name: 'Set Delete'}) RETURN n.name AS name") == [{"name": "x"}]


def test_answer_pipeline(fake):
    res = rag.answer("Những nước nào vừa trừng phạt Nga vừa viện trợ quân sự cho Ukraine?")
    assert {e["name"] for e in res["entities"]} >= {"Russia", "Ukraine"}
    assert {"SANCTIONED", "MILITARY_AID"} <= set(res["relation_hints"])
    assert res["rows"] == [{"name": "Russia"}] and res["cypher"].startswith("MATCH")
    ids = {n["id"] for n in res["graph"]["nodes"]}
    assert {"Q159", "Q212"} <= ids
    assert all(e["source"] in ids and e["target"] in ids for e in res["graph"]["edges"])
    assert res["citations"] and res["citations"][0]["used"]
    # the answer prompt carries the triples and numbered evidence
    prompt = fake.calls[-1][1]
    assert "CÂU BẰNG CHỨNG" in prompt and "[1]" in prompt and "-[SANCTIONED" in prompt


def test_cypher_repair_round(fake, monkeypatch):
    calls = []

    def flaky(c, limit=50):
        calls.append(c)
        if len(calls) == 1:
            raise ValueError("Invalid input")
        return []
    monkeypatch.setattr(graph, "run_generated", flaky)
    res = rag.answer("Putin đã điện đàm với ai?")
    assert len(calls) == 2 and res["cypher_error"] is None
    assert "failed with: Invalid input" in fake.calls[1][1]


def test_follow_up_reuses_entities(fake):
    first = rag.answer("Putin đã điện đàm với ai?")
    res = rag.answer("họ đã ký những gì?", history=[{"question": "Putin đã điện đàm với ai?",
                                                    "answer": first["answer"], "entities": first["entities"]}])
    assert [e["name"] for e in res["entities"]] == ["Vladimir Putin"]


def test_web_api(fake):
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    assert "DiploGraph" in c.get("/").text
    assert c.get("/api/overview").json()["model"] == "fake-slm"
    assert c.get("/api/search", params={"q": "putin"}).json()[0]["name"] == "Vladimir Putin"
    p = c.get("/api/entity/Q7747").json()
    assert p["node"]["name"] == "Vladimir Putin" and p["partners"] and p["graph"]["nodes"]
    assert c.get("/api/entity/nope").status_code == 404
    r = c.post("/api/chat", json={"question": "EU trừng phạt Nga như thế nào?", "history": []}).json()
    assert r["answer"] and r["graph"]["edges"]


def test_evaluate_runs(fake, monkeypatch, tmp_path):
    import json
    import evaluate_chat as ev
    qs = json.loads((ROOT / "app" / "eval_questions.json").read_text(encoding="utf-8"))
    assert len(qs) >= 30 and all(q["gold"] for q in qs)
    rep = ev.evaluate(qs[:3])
    assert rep["summary"]["ALL"]["n"] == 3 and rep["summary"]["ALL"]["link"] == 1.0
    # the fake answer names United Kingdom and Canada, which are gold answers of question 9
    q9 = next(q for q in qs if q["id"] == 9)
    assert ev.score(q9["gold"], ev.mentioned("United Kingdom và Canada"), "recall") == 0.4
