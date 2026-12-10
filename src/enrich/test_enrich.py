"""Offline self-checks for src/enrich (no network, no model):  python src/enrich/test_enrich.py"""
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ner_model as N  # noqa: E402
import wiki_events as W  # noqa: E402

# Wikipedia current-events wikitext -> kept sections only, markup and cited outlets removed
WT = """{{Current events|year=2024|month=01|day=5|content=
'''Armed conflicts and attacks'''
* [[Russian invasion of Ukraine]]
** [[Ukraine]] says it shot down 20 Russian drones over [[Odesa Oblast|Odesa]]. ([https://bbc.com/x BBC News])
'''International relations'''
*[[Antony Blinken]] meets [[Turkey|Turkish]] President [[Recep Tayyip Erdoğan]] in [[Istanbul]].<ref>x</ref> {{small|(Reuters)}}
;Sports
* [[FIFA]] announces something very long that must not be kept in the output text.
}}"""
assert W.to_text(WT).splitlines() == [
    "Ukraine says it shot down 20 Russian drones over Odesa.",
    "Antony Blinken meets Turkish President Recep Tayyip Erdoğan in Istanbul.",
], W.to_text(WT)

# model mentions overlapping a dictionary mention, and countries, are not "new"
row = {"dict": [{"start": 0, "end": 6}], "model": [
    {"text": "Macron", "start": 0, "end": 6, "type": "Person"},
    {"text": "Hamas", "start": 20, "end": 25, "type": "Organization"},
    {"text": "Chad", "start": 30, "end": 34, "type": "Country"}]}
assert [m["text"] for m in N.model_only(row)] == ["Hamas"]
assert N.strip_mention("the Houthis's") == "Houthis" and N.strip_mention("ông Tô Lâm") == "Tô Lâm"
assert N.prf(8, 2, 2)["f1"] == 0.8

# Wikidata acceptance rules
person = {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}],
                     "P39": [{"mainsnak": {"datavalue": {"value": {"id": "Q1"}}}}]}}
journalist = {"claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q5"}}}}]}}
assert N.accept(person, "Person") and not N.accept(journalist, "Person")

# write_entities appends in the existing formats and is idempotent in ner_added.csv
tmp = Path(tempfile.mkdtemp())
for f in ("persons.csv", "organizations.csv", "aliases.json", "aliases_cs.json"):
    shutil.copy(N.ENT / f, tmp / f)
N.ENT, N.ADDED = tmp, tmp / "ner_added.csv"
ent = {"labels": {"en": {"value": "Jane Testperson"}, "vi": {"value": "Jane Testperson"}},
       "aliases": {"en": [{"value": "J. Testperson"}]}, "descriptions": {"en": {"value": "test politician"}}}
for _ in range(2):
    N.write_entities([{"qid": "Q999999999", "type": "Person", "mentions": "Testperson", "count": 4, "ent": ent}])
rows = list(csv.DictReader((tmp / "persons.csv").open(encoding="utf-8")))
assert rows[-1]["qid"] == "Q999999999" and rows[-1]["description"] == "test politician"
assert json.loads((tmp / "aliases.json").read_text(encoding="utf-8"))["j. testperson"] == ["Q999999999"]
assert len(list(csv.DictReader(N.ADDED.open(encoding="utf-8")))) == 1
shutil.rmtree(tmp)
print("ok")

# slm.verify: a relation of a checked type survives only if the SLM extracts it too (mocked model)
import slm as S  # noqa: E402


class FakeLLM:
    model = "fake-slm"

    def chat(self, messages, schema=None, max_tokens=0):  # E1 = first entity of each sentence
        return json.dumps({"results": [{"id": 1, "relations": [
            {"source": "E1", "target": "E2", "relation": "ECONOMIC_AID", "confidence": 0.9}]}]})


S.LLM, S._llm = FakeLLM, FakeLLM()
tmp = Path(tempfile.mkdtemp())
S.PROC = tmp
ents = [{"qid": "Q30", "name": "United States", "type": "Country", "text": "US"},
        {"qid": "Q212", "name": "Ukraine", "type": "Country", "text": "Ukraine"}]
sent = {"sid": "a-1", "url": "u", "source": "guardian", "lang": "en", "date": "2024-01-01",
        "sentence": "The US gave Ukraine $1bn in economic aid.", "entities": ents, "triggers": ["ECONOMIC_AID"]}
(tmp / "sentences.jsonl").write_text(json.dumps(sent) + "\n" + json.dumps({**sent, "sid": "a-2"}) + "\n")
rel = lambda s, t: {"source": s, "target": t, "relation": "ECONOMIC_AID", "confidence": 0.9}  # noqa: E731
recs = [{**sent, "models": ["m1", "m2"], "relations": [rel("Q30", "Q212")], "rejected": []},
        {**sent, "sid": "a-2", "models": ["m1", "m2"], "relations": [rel("Q212", "Q30")], "rejected": []}]
(tmp / "relations.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
S.verify(["ECONOMIC_AID"], 4, 0.7)
out = {r["sid"]: r for r in map(json.loads, (tmp / "relations.jsonl").open())}
assert len(out["a-1"]["relations"]) == 1 and out["a-1"]["models"][-1] == "fake-slm"
assert out["a-2"]["relations"] == [] and out["a-2"]["rejected"][0]["reason"] == "slm_disagree"
assert (tmp / "relations.before_slm.jsonl").exists()
shutil.rmtree(tmp)
print("ok slm")

import relink as RL  # noqa: E402
old = {"sid": "a-1", "relations": [rel("Q30", "Q212")]}
found = [rel("Q30", "Q212"), rel("Q30", "Q148"), {**rel("Q212", "Q30"), "relation": "MET_WITH"}]
m = RL.merge(old, found, {"Q148"}, "slm")
assert m["relations"][0] == old["relations"][0] and len(m["relations"]) == 2  # old index kept, only China's relation added
assert m["relations"][1]["by"] == RL.BY and m["relinked"] == ["Q148"]
print("ok relink")
