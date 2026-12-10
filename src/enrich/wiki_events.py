"""Enrichment step 1b - a second, dated text source: Wikipedia "Portal:Current events" day pages.

Each day page is a list of short news summaries (with the outlet cited). We keep the bullets of the
"International relations", "Armed conflicts and attacks" and "Politics and elections" sections and store
one record per day in the crawler format, so the normal pipeline picks them up:

    python src/enrich/wiki_events.py --since 2016-01
    python src/preprocess.py --sources guardian vnexpress baoquocte wikipedia
Output: data/raw/wikipedia.jsonl (resumable: days already stored are skipped)
"""
from __future__ import annotations

import argparse
import calendar
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from crawl.common import JsonlStore, get  # noqa: E402

API = "https://en.wikipedia.org/w/api.php"
PAGE = "Portal:Current events/{y} {m} {d}"
KEEP = {"international relations", "armed conflicts and attacks", "politics and elections"}
MIN_CHARS = 40  # topic bullets ("* [[Gaza war]]") are shorter than any summary sentence


def clean(s: str) -> str:
    s = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->|<[^>]+>", "", s)
    while re.search(r"\{\{[^{}\n]*\}\}", s):  # innermost one-line templates; the page-wide wrapper spans lines
        s = re.sub(r"\{\{[^{}\n]*\}\}", "", s)
    s = re.sub(r"\[https?://\S+(?: [^\]]*)?\]", "", s)  # cited outlet: "([https://... BBC])"
    s = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"'{2,}", "", s)
    s = re.sub(r"\(\s*\)", "", s)
    return re.sub(r"\s+", " ", s).strip(" ;")


def to_text(wikitext: str) -> str:
    out, keep = [], False
    for line in wikitext.splitlines():
        stripped = line.strip()
        if not stripped.startswith("*") and re.match(r"^(?:;|''')", stripped):
            keep = clean(stripped.lstrip(";")).lower() in KEEP
        elif keep and stripped.startswith("*"):
            t = clean(stripped.lstrip("*"))
            if len(t) >= MIN_CHARS:
                out.append(t)
    return "\n".join(out)


def days(since: str, until: str):
    d, end = date.fromisoformat(since + "-01"), date.fromisoformat(until + "-01")
    end = end.replace(day=calendar.monthrange(end.year, end.month)[1])
    while d <= min(end, date.today()):
        yield d
        d += timedelta(days=1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2016-01", help="YYYY-MM")
    ap.add_argument("--until", default=date.today().strftime("%Y-%m"), help="YYYY-MM")
    args = ap.parse_args()

    store = JsonlStore("wikipedia")
    todo = {PAGE.format(y=d.year, m=calendar.month_name[d.month], d=d.day): d for d in days(args.since, args.until)}
    todo = {t: d for t, d in todo.items() if f"https://en.wikipedia.org/wiki/{t.replace(' ', '_')}" not in store.seen}
    titles, new = list(todo), 0
    for i in tqdm(range(0, len(titles), 50), desc="wikipedia (50 days / request)"):
        params = {"action": "query", "format": "json", "formatversion": 2, "prop": "revisions",
                  "rvprop": "content", "rvslots": "main", "titles": "|".join(titles[i:i + 50])}
        for p in get(API, params=params, delay=0.5).json()["query"]["pages"]:
            if p.get("missing") or not p.get("revisions"):
                continue
            text = to_text(p["revisions"][0]["slots"]["main"]["content"])
            if not text:
                continue
            store.add({"url": f"https://en.wikipedia.org/wiki/{p['title'].replace(' ', '_')}",
                       "title": p["title"].split("/", 1)[1], "date": todo[p["title"]].isoformat(),
                       "source": "wikipedia", "lang": "en", "section": "current_events", "description": "",
                       "text": text})
            new += 1
    print(f"Done: +{new} days, {len(store)} total -> {store.path}")


if __name__ == "__main__":
    main()
