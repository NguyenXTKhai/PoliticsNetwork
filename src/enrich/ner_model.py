"""Enrichment step 2 - model-based NER (GLiNER, multilingual) next to the Wikidata dictionary.

The dictionary (preprocess.py) can only link names it already knows. A zero-shot NER model finds
person / organization mentions the dictionary misses; frequent ones are linked to Wikidata and become
new graph nodes.

    python src/enrich/ner_model.py scan --max-sentences 20000   # -> data/processed/ner_scan.jsonl
    python src/enrich/ner_model.py link --min-count 3           # -> new rows in data/entities/*.csv, aliases.json
    python src/enrich/ner_model.py sample --n 200               # -> reports/ner_eval_sample.csv (fill "gold")
    python src/enrich/ner_model.py score                        # -> reports/ner_eval_result.json

scan   candidate sentences (a diplomatic trigger word + >= 1 dictionary entity) of data/raw/*.jsonl,
       dictionary mentions and model mentions side by side.
link   model-only person / organization mentions seen >= --min-count times are searched on Wikidata.
       Accepted: humans with a position held (P39) or a political occupation, and international /
       intergovernmental / political organizations, whose Wikidata label or alias equals the mention.
       They are appended to persons.csv / organizations.csv and aliases.json (same columns and format) and
       listed in data/entities/ner_added.csv. Then run preprocess.py -> extract_rel.py -> build_graph.py.
       seed_wikidata.py rewrites those files: run "link" again after it (already known QIDs are skipped).
score  precision / recall / F1 of dictionary, model and dictionary+model against the hand-labelled gold
       mentions (exact match of the mention text, case-insensitive).
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import requests
from tqdm import tqdm

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
import preprocess as P  # noqa: E402
from lexicon import find_triggers  # noqa: E402
from seed_wikidata import API, MIN_ALIAS_LEN, SHORT_ALIAS, UA, norm  # noqa: E402

ROOT = SRC.parent
ENT, PROC, REP = ROOT / "data" / "entities", ROOT / "data" / "processed", ROOT / "reports"
SCAN, ADDED = PROC / "ner_scan.jsonl", ENT / "ner_added.csv"
SAMPLE, RESULT = REP / "ner_eval_sample.csv", REP / "ner_eval_result.json"

MODEL = "urchade/gliner_multi-v2.1"  # mDeBERTa-v3 base, ~0.2B parameters, English + Vietnamese
LABELS = {"person": "Person", "organization": "Organization", "country": "Country"}
POLITICAL_JOBS = {"Q82955", "Q193391", "Q372436"}  # politician, diplomat, statesperson
ORG_CLASSES = {"Q245065", "Q484652", "Q1335818", "Q7210356"}  # intergov., international org, supranational union, political org


def strip_mention(t: str) -> str:
    t = re.sub(r"^(?:the|ông|bà|ngài)\s+", "", t.strip(), flags=re.I)
    return re.sub(r"(?:'s|’s)$", "", t).strip(" ,.;:\"'")


# ---------------------------------------------------------------- scan
def dict_sentences(art: dict):
    """(sentence, dictionary mentions) for every sentence of an article, as preprocess.process_article links them."""
    lang, date = art["lang"], art.get("date", "")
    text = P.vn_norm(art["title"] + "\n" + art["text"])
    sents = [s for s in P.split_sentences(text, lang) if P.MIN_SENT_CHARS <= len(s) <= P.MAX_SENT_CHARS]
    first = [P.match_dict(s, {}, lang) for s in sents]
    local = {}
    for ments in first:  # article-local surname aliases ("Macron" after "Emmanuel Macron")
        for m in ments:
            q = P.disambiguate(m, date)
            parts = m["text"].split()
            if P.R["etype"].get(q) == "Person" and len(parts) >= 2 and len(parts[-1]) >= 3 and parts[-1][0].isupper():
                local.setdefault(parts[-1], q)
    for s, ments in zip(sents, first):
        if local:
            ments = P.match_dict(s, local, lang)
        for m in ments:
            m["qid"] = P.disambiguate(m, date)
        P.add_role_mentions(s, ments, lang, date)
        yield s, ments


def articles_from_relations() -> list[dict]:
    """Without data/raw/: rebuild each article from its extracted sentences in relations.jsonl (in sentence order)."""
    print("  no crawled articles: using the sentences of relations.jsonl")
    by_url: dict[str, dict] = {}
    for line in (PROC / "relations.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        a = by_url.setdefault(r["url"], {"url": r["url"], "lang": r["lang"], "date": r["date"], "title": "", "sents": {}})
        a["sents"][int(r["sid"].rsplit("-", 1)[1])] = r["sentence"]
    for a in by_url.values():
        sents = a.pop("sents")
        a["text"] = "\n".join(sents[k] for k in sorted(sents))
    return list(by_url.values())


def scan(max_sentences: int, sources: list[str], threshold: float, seed: int) -> None:
    from gliner import GLiNER
    model = GLiNER.from_pretrained(MODEL)
    P.load_resources()
    arts = list(P.iter_articles(sources, None)) or articles_from_relations()
    random.Random(seed).shuffle(arts)  # a partial scan is still spread over sources and years
    n = 0
    with SCAN.open("w", encoding="utf-8") as f, tqdm(total=max_sentences, desc="NER scan") as bar:
        for art in arts:
            for s, ments in dict_sentences(art):
                if not ments or not find_triggers(s, art["lang"]):
                    continue
                pred = model.predict_entities(s, list(LABELS), threshold=threshold)
                f.write(json.dumps({
                    "url": art["url"], "lang": art["lang"], "date": art.get("date", ""), "sentence": s,
                    "dict": [{"text": m["text"], "start": m["start"], "end": m["end"], "qid": m["qid"],
                              "type": P.R["etype"].get(m["qid"], ""), "via": m["via"]} for m in ments],
                    "model": [{"text": p["text"], "start": p["start"], "end": p["end"], "type": LABELS[p["label"]],
                               "score": round(p["score"], 3)} for p in pred],
                }, ensure_ascii=False) + "\n")
                n += 1
                bar.update()
                if n >= max_sentences:
                    print(f"{n} sentences -> {SCAN.relative_to(ROOT)}")
                    return
    print(f"{n} sentences -> {SCAN.relative_to(ROOT)}")


def model_only(row: dict) -> list[dict]:
    """Model mentions (person / organization) that overlap no dictionary mention."""
    return [m for m in row["model"] if m["type"] != "Country"
            and not any(m["start"] < d["end"] and d["start"] < m["end"] for d in row["dict"])]


# ---------------------------------------------------------------- link
def wikidata(params: dict) -> dict:
    r = requests.get(API, params={"format": "json", **params}, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    return r.json()


def claim_ids(ent: dict, prop: str) -> set[str]:
    return {c["mainsnak"].get("datavalue", {}).get("value", {}).get("id")
            for c in ent.get("claims", {}).get(prop, [])} - {None}


def accept(ent: dict, typ: str) -> bool:
    if typ == "Person":
        return "Q5" in claim_ids(ent, "P31") and bool(ent["claims"].get("P39") or claim_ids(ent, "P106") & POLITICAL_JOBS)
    return bool(claim_ids(ent, "P31") & ORG_CLASSES)


def link(min_count: int) -> None:
    P.load_resources()
    known = set(P.R["etype"])
    counts, types, langs = Counter(), defaultdict(Counter), {}
    for line in SCAN.open(encoding="utf-8"):
        row = json.loads(line)
        for m in model_only(row):
            t = strip_mention(m["text"])
            if len(t) > SHORT_ALIAS or (len(t) >= MIN_ALIAS_LEN and t.isupper()):
                counts[t] += 1
                types[t][m["type"]] += 1
                langs.setdefault(t, row["lang"])
    todo = [(t, c) for t, c in counts.most_common() if c >= min_count]
    print(f"{len(counts)} distinct model-only mentions, {len(todo)} seen >= {min_count} times")

    added = {}  # qid -> row of ner_added.csv
    for t, c in tqdm(todo, desc="Wikidata linking"):
        typ = types[t].most_common(1)[0][0]
        hits = wikidata({"action": "wbsearchentities", "search": t, "language": langs[t], "uselang": "en",
                         "limit": 3, "type": "item"}).get("search", [])
        hits = [h for h in hits if norm(h.get("match", {}).get("text", "")) == norm(t)]  # exact label/alias only
        if not hits:
            continue
        ents = wikidata({"action": "wbgetentities", "ids": "|".join(h["id"] for h in hits),
                         "props": "labels|aliases|descriptions|claims", "languages": "en|vi"})["entities"]
        for h in hits:  # search order = Wikidata relevance
            ent = ents.get(h["id"], {})
            if accept(ent, typ):
                if h["id"] in added:
                    added[h["id"]]["mentions"] += f" | {t}"
                    added[h["id"]]["count"] += c
                elif h["id"] not in known:
                    added[h["id"]] = {"qid": h["id"], "type": typ, "mentions": t, "count": c, "ent": ent}
                break  # the most relevant acceptable item wins, even when it is already a known node

    write_entities(list(added.values()))


def write_entities(rows: list[dict]) -> None:
    def label(ent, lang):
        return ent.get("labels", {}).get(lang, {}).get("value", "")

    for typ, fname, extra in (("Person", "persons.csv", "description"), ("Organization", "organizations.csv", "members")):
        new = [r for r in rows if r["type"] == typ]
        with (ENT / fname).open("a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, ["qid", "name", "name_vi", extra])
            for r in new:
                e = r["ent"]
                w.writerow({"qid": r["qid"], "name": label(e, "en"), "name_vi": label(e, "vi") or label(e, "en"),
                            extra: e.get("descriptions", {}).get("en", {}).get("value", "") if extra == "description" else ""})
    for fname, short in (("aliases.json", False), ("aliases_cs.json", True)):
        path = ENT / fname
        d = json.loads(path.read_text(encoding="utf-8"))
        for r in rows:
            e = r["ent"]
            names = [v["value"] for v in e.get("labels", {}).values()]
            names += [a["value"] for lst in e.get("aliases", {}).values() for a in lst] + r["mentions"].split(" | ")
            for n in names:
                k = norm(n)
                if not short and len(k) > SHORT_ALIAS:
                    d[k] = sorted(set(d.get(k, [])) | {r["qid"]})
                elif short and MIN_ALIAS_LEN <= len(k) <= SHORT_ALIAS and n.isupper():
                    key = unicodedata.normalize("NFC", n.strip())
                    d[key] = sorted(set(d.get(key, [])) | {r["qid"]})
        path.write_text(json.dumps(dict(sorted(d.items())), ensure_ascii=False, indent=0), encoding="utf-8")
    new_ids = {r["qid"] for r in rows}
    old = [r for r in csv.DictReader(ADDED.open(encoding="utf-8")) if r["qid"] not in new_ids] if ADDED.exists() else []
    fields = ["qid", "type", "name", "description", "mentions", "count"]
    with ADDED.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(old)
        for r in rows:
            w.writerow({"qid": r["qid"], "type": r["type"], "name": label(r["ent"], "en"),
                        "description": r["ent"].get("descriptions", {}).get("en", {}).get("value", ""),
                        "mentions": r["mentions"], "count": r["count"]})
    print(f"+{sum(r['type'] == 'Person' for r in rows)} persons, +{sum(r['type'] == 'Organization' for r in rows)} "
          f"organizations -> data/entities/ (listed in {ADDED.name})")


# ---------------------------------------------------------------- evaluation
def mention_set(items: list[dict]) -> set[str]:
    return {strip_mention(m["text"]).lower() for m in items}


def sample(n: int, seed: int) -> None:
    rows = [json.loads(line) for line in SCAN.open(encoding="utf-8")]
    rows = random.Random(seed).sample(rows, min(n, len(rows)))
    REP.mkdir(exist_ok=True)
    with SAMPLE.open("w", encoding="utf-8-sig", newline="") as f:  # BOM: Excel shows Vietnamese correctly
        w = csv.DictWriter(f, ["id", "lang", "sentence", "dict", "model", "gold"])
        w.writeheader()
        for i, r in enumerate(rows):
            names = [d for d in r["dict"] if not d["via"].startswith("role")]  # role phrases are not names
            w.writerow({"id": i, "lang": r["lang"], "sentence": r["sentence"],
                        "dict": " | ".join(sorted(mention_set(names))), "model": " | ".join(sorted(mention_set(r["model"]))),
                        "gold": ""})
    print(f"{len(rows)} sentences -> {SAMPLE.relative_to(ROOT)}\n"
          "Fill 'gold' with every name of a person, country or organization in the sentence, separated by ' | '.")


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
            "tp": tp, "fp": fp, "fn": fn}


def score() -> None:
    rows = [r for r in csv.DictReader(SAMPLE.open(encoding="utf-8-sig")) if r["gold"].strip()]
    split = lambda s: {strip_mention(x).lower() for x in s.split("|") if x.strip()}  # noqa: E731
    res = {"sentences": len(rows)}
    for name, pred in (("dictionary", lambda r: split(r["dict"])), ("model", lambda r: split(r["model"])),
                       ("dictionary+model", lambda r: split(r["dict"]) | split(r["model"]))):
        tp = fp = fn = 0
        for r in rows:
            g, p = split(r["gold"]), pred(r)
            tp, fp, fn = tp + len(g & p), fp + len(p - g), fn + len(g - p)
        res[name] = prf(tp, fp, fn)
    RESULT.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps(res, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--max-sentences", type=int, default=20000)
    s.add_argument("--sources", nargs="+", default=["guardian", "vnexpress", "baoquocte", "wikipedia"])
    s.add_argument("--threshold", type=float, default=0.5)
    s.add_argument("--seed", type=int, default=2026)
    sub.add_parser("link").add_argument("--min-count", type=int, default=3)
    m = sub.add_parser("sample")
    m.add_argument("--n", type=int, default=200)
    m.add_argument("--seed", type=int, default=2026)
    sub.add_parser("score")
    a = ap.parse_args()
    if a.cmd == "scan":
        scan(a.max_sentences, a.sources, a.threshold, a.seed)
    elif a.cmd == "link":
        link(a.min_count)
    elif a.cmd == "sample":
        sample(a.n, a.seed)
    else:
        score()


if __name__ == "__main__":
    main()
