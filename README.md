# PoliticsNetwork

**A social network of Heads of State and International Organizations, extracted from diplomatic news with NLP.**

The project crawls the *World / International* sections of English and Vietnamese online newspapers
(The Guardian, VnExpress, *Báo Thế giới & Việt Nam*), links mentions of leaders, countries and international
organizations to Wikidata, extracts diplomatic actions between them with an LLM ensemble, and stores the
result as a property graph in **Neo4j**. On top of the graph, a **GraphRAG chatbot** with a small language model
(`qwen3.5:4b`, ≤ 9B parameters) answers multi-hop questions in Vietnamese and shows its reasoning as a graph, with the
news sentence behind every step.

## Results

| | Requirement | Result |
|---|---|---|
| Nodes | ≥ 2,000 | **2,130** (1,822 extracted from news, 308 added from Wikidata) |
| Edges | ≥ 5,000 | **11,687** |
| Relation types | ≥ 10 | **16** (11 extracted from text + 5 structural) |
| Precision | > 90% | **92.7%** raw (Wilson 95% CI 89.2–95.1%), **93.4%** weighted by relation type (CI 90.8–96.0%), on 314 manually labelled relations |

- Data: 83,232 articles (Guardian 56,395 from 2016 · baoquocte 19,301 and VnExpress 7,536 from 2024), up to Nov 2026,
  239,183 candidate sentences, 65,715 sentences processed by the LLM.
- Inter-annotator agreement on a blind double-annotated subset of 108: 83.3% raw, Cohen's κ = 0.26
  (low because ~87% of the labels are positive - the kappa paradox); the prevalence-robust measures give
  Gwet's AC1 = 0.78 and PABAK = 0.67.
- Nodes added from Wikidata (KB enrichment): 96.7% correct on 60 sampled nodes.
- Network: one connected component, average degree 9.2, average shortest path 3.06 (exact), 11 Louvain communities
  (modularity 0.40), an innermost core of 35 entities. Statistics: [reports/stats.md](reports/stats.md);
  small world, ranking, communities and core: [reports/sna.md](reports/sna.md).
- Small world (diplomatic relations, 1,157 nodes): two nodes are 3.05 steps apart on average, 76% of the pairs at most 3 steps,
  σ = 33.2 against random graphs of the same size. Vietnam ranks 2nd by PageRank overall, 1st in the Vietnamese news and
  160th in The Guardian.
- Chatbot: the plan of the model has the same answer set as the hand-written gold plan for **97%** of 34 held-out questions
  (keyword planner: 59%), and for 9 / 9 of the 2–3 hop ones; asked in English, 88%. An answer takes 10–25 s on a 4 GB laptop GPU
  ([step 9](#step-9--chatbot-evaluation)).

---

## Tech stack

| Layer | Tools |
|---|---|
| Crawling | `requests`, `trafilatura`, Guardian Open Platform API, sitemaps / archive pages |
| Sentence splitting | `underthesea` (Vietnamese), `spaCy` rule-based sentencizer (English, no model download) |
| Entity linking | Wikidata SPARQL (via `requests`) → bilingual alias dictionary, longest-match, date-aware disambiguation |
| Relation extraction | Trigger lexicon pre-filter + LLM ensemble (2 models must agree) via **[9router](https://9router.com/)** (OpenAI-compatible gateway, `openai` SDK) + rule validation |
| Graph database | **Neo4j 5.26** + APOC + Graph Data Science (Docker) |
| Chatbot (GraphRAG) | entity linking with the step 3 dictionary → JSON plan constrained by a schema → read-only Cypher per hop; Ollama (`qwen3.5:4b`, Docker) |
| Web interface | FastAPI + `uvicorn`; React 19 + Vite, Tailwind CSS 4, components in the style of shadcn/ui on Radix UI, `lucide-react` icons; own SVG graph drawing (`web/`, the built page is included) |
| Analysis | `networkx` (+ `scipy`), `matplotlib`, Neo4j GDS |

---

## Project structure

```
PoliticsNetwork/
├── cypher/
│   ├── 00_schema.cypher           # constraint & name indexes (optional, load_neo4j creates the constraint)
│   └── 01_queries.cypher          # example analysis queries (demo)
├── data/
│   ├── raw/                       # crawled articles (git-ignored, ~600 MB)
│   ├── entities/                  # Wikidata snapshot: persons, countries, organizations, positions,
│   │                              #   memberships, alias dictionaries (committed)
│   ├── processed/
│   │   ├── sentences.jsonl        # candidate sentences + linked entities (git-ignored, ~200 MB)
│   │   ├── entity_links.jsonl.gz  # compact copy of the entity links (committed; used in a fresh clone)
│   │   ├── relations.jsonl        # LLM extraction output (committed)
│   │   └── preprocess_stats.json
│   └── graph/                     # nodes / edges (.json, .csv), network.graphml (git-ignored)
├── reports/
│   ├── stats.json, stats.md, figures/      # network statistics
│   ├── sna.json, sna.md                    # social network analysis
│   ├── ANNOTATION_GUIDE.md                 # labelling rules for the precision evaluation
│   ├── eval_sample.csv, eval_kb_sample.csv # evaluation samples with the final labels
│   ├── eval_subset_B.csv                   # blind labels of annotator B (used for kappa)
│   ├── eval_*_claude.csv                   # LLM-assisted pre-labels (source of label A, for transparency)
│   └── eval_strata.json, eval_*result.json # stratum sizes, scores
├── src/
│   ├── check_env.py               # environment check (Neo4j + 9router)
│   ├── seed_wikidata.py           # step 1: entities, positions, memberships, aliases
│   ├── crawl/                     # step 2: guardian.py, vnexpress.py, baoquocte.py, common.py
│   ├── preprocess.py              # step 3: sentence split, entity linking (uses lexicon.py)
│   ├── lexicon.py                 # relation types and trigger words (VI + EN)
│   ├── extract_rel.py             # step 4: LLM ensemble relation extraction
│   ├── build_graph.py             # step 5: aggregate edges, QC rules, Agreement/Event nodes, KB enrichment
│   ├── load_neo4j.py              # step 5: load the graph into Neo4j
│   ├── stats.py                   # step 6: network statistics and figures
│   ├── sna.py                     # step 6: small world, ranking, communities, k-core, node_metrics.csv
│   ├── evaluate.py                # step 7: sampling and scoring (precision, kappa)
│   ├── chatbot/                   # step 8: linker.py, plan.py, graph.py, llm.py, engine.py
│   ├── ask.py                     # step 8: ask a question on the command line
│   ├── webapp/                    # step 8: server.py (FastAPI), record_demo.py and static/ (the built page, do not edit)
│   ├── eval_chatbot.py            # step 9: question understanding on data/eval/chatbot_questions.jsonl
│   └── eval_gold.py               # step 9: gold answers computed without the chatbot (end-to-end test)
├── web/                           # step 8: React sources of the web interface (chat, reasoning graph, explorer, SNA);
│                                  #   src/ui.jsx = UI components, src/style.css = Tailwind theme and graph styles
├── data/eval/chatbot_questions.jsonl  # 90 test questions with gold plans (step 9)
├── data/eval/chatbot_questions_en.jsonl  # English translations of the 34 test questions (step 9, --english)
├── data/eval/chatbot_gold_answers.jsonl  # 31 questions with gold answers from src/eval_gold.py (step 9, --gold-answers)
├── data/demo/                     # questions recorded for the demo and their answers (step 8)
├── docker-compose.yml             # Neo4j 5.26 + APOC + GDS; Ollama (profile "chatbot")
├── environment.yml                # conda environment (Python 3.12 + requirements.txt)
├── requirements.txt               # pinned pip dependencies
└── .env.example                   # environment variable template
```

---

## Graph model

### Nodes

Every node has the label `Entity` plus one type label. `id` is unique.

| Label | Count | `id` | Description |
|---|---|---|---|
| `Person` | 1,238 | Wikidata QID | Heads of state / government, ministers, ambassadors, heads of organizations |
| `Country` | 182 | Wikidata QID | Sovereign states |
| `Organization` | 80 | Wikidata QID | UN, NATO, EU, ASEAN, G7, WHO, ... |
| `Agreement` | 355 | `agr:<slug>` | Treaties, deals, MoUs named in the news |
| `Event` | 275 | `evt:<slug>` | Summits, meetings, forums named in the news |

Properties: `name`, `name_vi`, `description`, `iso3` (countries), `degree`, `first_date` (Agreement / Event),
`origin` (`news` = extracted from text, `kb` = added from Wikidata because the person is mentioned in the news).

### Relationships

| Type | Count | Source | Meaning |
|---|---|---|---|
| `MET_WITH` | 2,021 | text (symmetric) | held talks / met |
| `PHONE_CALL` | 546 | text (symmetric) | phone or video call |
| `VISITED` | 918 | text | official / state visit |
| `SIGNED_AGREEMENT` | 497 | text (symmetric) | signed an agreement, treaty, MoU, joint statement |
| `UPGRADED_PARTNERSHIP` | 101 | text (symmetric) | established / upgraded relations or partnership |
| `MILITARY_AID` | 108 | text | provided or pledged weapons / military aid |
| `ECONOMIC_AID` | 211 | text | provided or pledged economic / humanitarian aid, loans |
| `SANCTIONED` | 226 | text | imposed sanctions / embargo |
| `EXPELLED_DIPLOMAT` | 97 | text | expelled diplomats, recalled ambassador, cut ties |
| `CONDEMNED` | 993 | text | condemned, criticised, accused, threatened |
| `SUPPORTED` | 721 | text | supported, praised, welcomed |
| `PARTY_TO` | 803 | text | party to an `Agreement` node |
| `ATTENDED` | 792 | text | attended an `Event` node |
| `LEADER_OF` | 1,604 | Wikidata | Person → Country / Organization (one edge per position title; `terms` list) |
| `AMBASSADOR_OF` | 111 | Wikidata | Person → Country |
| `MEMBER_OF` | 1,938 | Wikidata (+ manual fixes) | Country → Organization |

Edge properties: `weight` (number of supporting sentences, or number of terms for `LEADER_OF`), `confidence`,
`directed`, `first_date`, `last_date`, `sources` / `langs` (JSON counts), `evidence` (JSON list of up to 3
sentences with URL and date), `example`, `example_url`; structural edges also `role`, `title`, `terms`.

---

## Setup

### 1. Prerequisites

- **Git**
- **Miniconda / Anaconda**
- **Docker Desktop** (≈ 4 GB RAM free for Neo4j)
- For the chatbot: ≈ 2 GB more RAM and 12 GB disk for Ollama and the model, preferably an **NVIDIA GPU with 4 GB** or more
  (without one the model runs on the CPU, about 1–2 minutes per answer instead of 10–25 s)
- Only to re-run the LLM extraction: **Node.js ≥ 18** + **9router** (`npm install -g 9router`)
- Only to change the web interface: **Node.js ≥ 22**

### 2. Clone and create the environment

```powershell
git clone https://github.com/NguyenXTKhai/PoliticsNetwork.git
cd PoliticsNetwork
conda env create -f environment.yml
conda activate politics-network
```

Without conda: Python 3.12 + `pip install -r requirements.txt`.

**Windows console & Vietnamese text:** run `chcp 65001` and `$env:PYTHONIOENCODING="utf-8"`.

### 3. Configure environment variables

```powershell
Copy-Item .env.example .env
```

| Variable | Needed for | Value |
|---|---|---|
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Neo4j | `bolt://localhost:7687`, `neo4j`, password set on first start of the container |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | step 4 only | 9router endpoint (`http://localhost:20128/v1`), key and default model / combo |
| `GUARDIAN_API_KEY` | step 2 only | free key from <https://open-platform.theguardian.com/access/> |
| `CHAT_BASE_URL`, `CHAT_MODEL`, `CHAT_API_KEY` | step 8 | the defaults use Ollama from `docker-compose.yml`; any OpenAI-compatible server works |
| `CHAT_GPU_LAYERS` | step 8 | `99` = whole model on the GPU (default), `auto` = Ollama splits it between GPU and CPU |
| `CHAT_TIMEOUT` | step 8 | seconds per model call before the keyword planner and the template take over (default 180, 30 with `--demo`) |

### 4. Start Neo4j

```powershell
docker compose up -d
docker logs -f neo4j-diplomacy      # wait for "Started." then Ctrl+C
```

- The first start takes 2–4 minutes (downloading the APOC / GDS plugins, needs internet).
- Warnings such as `GDS license state: unlicensed` are harmless.
- Data persists in `./neo4j/` (git-ignored). `data/graph/` is mounted as `/import`.
- Neo4j Browser: <http://localhost:7474> — user `neo4j`, password from `.env`.

### 5. (Only for step 4) Start 9router

```powershell
9router            # dashboard: http://localhost:20128
```

Connect the providers (e.g. Agnes, OpenRouter, OpenCode), copy the API key into `.env`, then check:

```powershell
python src/check_env.py     # [OK] Neo4j | APOC | GDS ...   [OK] 9router | <model> | {...}
```

---

## Quick start: rebuild the reported results (fresh clone)

The repository freezes every non-deterministic input, so the graph and all numbers can be rebuilt
**without crawling and without any LLM / API call**:

| Committed file | Freezes |
|---|---|
| `data/entities/` | Wikidata snapshot (+ manual label fixes) |
| `data/processed/relations.jsonl` | LLM extraction output |
| `data/processed/entity_links.jsonl.gz` | entity links per sentence (compact copy of the git-ignored `sentences.jsonl`) |
| `reports/eval_*.csv` | human annotation labels |

```powershell
docker compose up -d
python src/build_graph.py      # -> data/graph/ (2,130 nodes, 11,687 edges, 16 types)
python src/load_neo4j.py       # -> Neo4j (wipes and reloads)
python src/stats.py            # -> reports/stats.*, reports/figures/, data/graph/network.graphml
python src/sna.py              # -> reports/sna.*, reports/figures/sna_*.png, data/graph/node_metrics.csv (~3 min)
python src/evaluate.py score   # -> reports/eval_result.json
python src/evaluate.py score --file reports/eval_kb_sample.csv
```

Then open <http://localhost:7474> and try the queries in [cypher/01_queries.cypher](cypher/01_queries.cypher),
or start the chatbot ([step 8](#step-8--chatbot-graphrag-multi-hop-questions)).
`load_neo4j.py` also stores the ranks and communities of `data/graph/node_metrics.csv` (committed), so run it again after `sna.py`
if that file changed.

A fresh clone can **not** re-run `preprocess.py` / `extract_rel.py` (they need the crawled articles
`data/raw/`, ~600 MB, not in git; re-crawling may return a slightly different article set) or
`evaluate.py sample-kb` (needs the sentence text). `preprocess.py` refuses to run without `data/raw/`, so it
cannot overwrite the committed files by accident.

---

## Full data pipeline

Run all commands from the project root with the conda env active. Steps 1–4 change the results; do not
re-run them unless that is intended.

### Step 1 — Seed entities from Wikidata (~2 min)

```powershell
python src/seed_wikidata.py              # office terms ending in/after 2000
```

Writes `data/entities/`: `persons.csv` (18,169 office holders), `countries.csv` (197), `organizations.csv`
(166), `positions.csv` (23,813 → `LEADER_OF` / `AMBASSADOR_OF`), `memberships.csv` (4,721 → `MEMBER_OF`) and
two alias dictionaries:

- `aliases.json` — names longer than 4 characters, matched case-insensitively (`"tập cận bình"` → Xi Jinping)
- `aliases_cs.json` — short names / acronyms, matched case-sensitively (`"Anh"`, `"Mỹ"`, `"NATO"`, `"LHQ"`)

Vietnamese press names are added in `manual_aliases.csv` (`alias,enwiki`). Wrong (vandalised) Wikidata
labels are corrected in `LABEL_FIX` / `BAD_ALIAS` inside `seed_wikidata.py`. Wikidata membership gaps are
corrected in `manual_memberships.csv` (applied by `build_graph.py`): it records the Netherlands / Denmark
memberships on the constituent country, not on the *Kingdom of …* used in the graph (EU, NATO, OECD, WHO …), still lists
Australia in ASEAN and Angola in OPEC, and lacks the members of the Quad, CPTPP and RCEP and some of the GCC and SCO.
Re-running fetches a newer Wikidata snapshot, so ids, positions and aliases may differ.

### Step 2 — Crawl news articles (resumable)

| Source | Command | Method |
|---|---|---|
| The Guardian (EN) | `python -m src.crawl.guardian --from 2016-01-01` | Open Platform API, `section=world`, diplomacy query |
| VnExpress — Thế giới (VI) | `python -m src.crawl.vnexpress --since 2024-01` | weekly date-range archive |
| Báo Thế giới & Việt Nam (VI) | `python -m src.crawl.baoquocte --since 2024-01` | monthly sitemaps |

- Vietnamese URLs are pre-filtered by diplomatic slug keywords (`tong-thong`, `hoi-dam`, `trung-phat`, ...);
  `--all` disables the filter.
- Polite crawling: 3 worker threads, ~1 s delay, retries with exponential backoff.
- Output `data/raw/<source>.jsonl`; already-saved URLs are skipped, so re-run the same command after an
  interruption. baoquocte.vn publishes no monthly sitemaps for 2025.

### Step 3 — Preprocessing & entity linking

```powershell
python src/preprocess.py                                 # all sources, 4 worker processes
python src/preprocess.py --sources guardian --limit 200  # quick test
```

1. **De-duplication** of articles (URL, normalized title) and sentences (exact text).
2. **Normalization** — Unicode NFC and one Vietnamese tone-mark style (`hoà` → `hòa`).
3. **Sentence splitting** — spaCy `sentencizer` (EN), `underthesea.sent_tokenize` (VI); 30–800 characters.
4. **Entity linking** (dictionary, longest match first): proper-noun check for long aliases, case-sensitive
   short aliases, stop-listed generic titles, surname-only person aliases within an article after the full
   name, role mentions ("Tổng thống Philippines", "the UK prime minister") resolved to the office holder on
   the article date, ambiguous aliases resolved by date.
5. **Filtering** — keep sentences with ≥ 2 distinct entities and ≥ 1 diplomatic trigger word
   (`src/lexicon.py`, 11 relation types, VI + EN).

Output: `sentences.jsonl`, `entity_links.jsonl.gz`, `preprocess_stats.json` in `data/processed/`.

### Step 4 — Relation extraction with LLM ensembles (resumable)

```powershell
python src/extract_rel.py --workers 4 `
    --ensemble agnes/agnes-2.5-flash+agnes/agnes-3.0-flash `
    --ensemble "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free+openrouter/nvidia/nemotron-3.5-super-vl:free" `
    --ensemble oc/deepseek-v4.1-flash-free+oc/glm-5.3-flash-free
```

- Batches of 15 sentences; each linked entity gets a local id (E1, E2, ...) so the model cannot invent nodes.
  The model answers JSON (relation, source, target, confidence, agreement / event name).
- **Ensemble agreement**: a relation is kept only when both models of an ensemble return it (same type,
  endpoints, direction); the second model only re-checks sentences where the first found something.
- **Rule validation**: type constraints (e.g. `MILITARY_AID` source is a Country / Organization), trigger
  compatibility, no self-loops, a person is never related to the state he/she represents, confidence ≥ 0.7.
- Several ensembles share one queue (one per provider); a provider that runs out of its daily quota retires.
- **Coverage-first order**: sentences mentioning entities not yet in the graph go first.
- Output `relations.jsonl` (append-only; the latest record per sentence wins), call log `llm_calls.log`.

### Step 5 — Build the graph and load Neo4j

```powershell
python src/build_graph.py              # -> data/graph/nodes|edges.(json|csv)
python src/load_neo4j.py               # wipes and loads; --keep to MERGE
```

- Text relations aggregated per (source, target, type): weight, first/last date, languages, sources,
  up to 3 evidence sentences with URLs. QC rules drop relations whose sentence lacks the required cue
  (an `EXPELLED_DIPLOMAT` needs "expel / recall / cut ties ...") or whose endpoint is no longer linked.
- Agreement / Event nodes from the names the LLM extracted: generic names ("summit", "joint statement"),
  places, aggregates ("37 agreements") and names of existing organizations are dropped; variants of one
  recurring event are merged (`Davos`, `WEF` → World Economic Forum).
- Structural edges from Wikidata between graph nodes; one `LEADER_OF` edge per (person, place, title) with
  all terms.
- **KB enrichment** (`--kb-min-mentions 3`, 0 = off): persons linked by full name in ≥ 3 news sentences who
  hold a Wikidata position at a graph node are added with that edge (`origin = "kb"`).

### Step 6 — Network statistics

```powershell
python src/stats.py    # -> reports/stats.json, stats.md, figures/*.png, data/graph/network.graphml (Gephi)
```

Density, degree distribution, components, clustering, assortativity, sampled shortest paths, PageRank and
betweenness (diplomatic edges), Louvain communities and modularity.

```powershell
python src/sna.py      # -> reports/sna.json, sna.md, figures/sna_*.png, data/graph/node_metrics.csv
```

- **Small world**: exact average shortest path and clustering, compared with 20 Erdős–Rényi graphs (same n, m) and
  20 degree-preserving random graphs.
- **Ranking**: PageRank (plain, weighted, personalized to Vietnam, per news language), degree, betweenness, HITS and
  their Spearman correlations. Symmetric relations count in both directions.
- **Communities and core**: best of 20 Louvain runs with a stability check (ARI), nucleus of each community, k-core.
- `node_metrics.csv` holds the rank, community and core number of every node for use in the application.

### Step 7 — Precision evaluation

```powershell
python src/evaluate.py sample --n 300       # stratified by relation type (floor 10) -> reports/eval_sample.csv
python src/evaluate.py sample-kb --n 60     # KB-enriched nodes                    -> reports/eval_kb_sample.csv
python src/evaluate.py merge-b              # copy annotator B's blind labels into eval_sample.csv
python src/evaluate.py score                # precision (raw + weighted), Wilson CI, kappa / AC1 / PABAK, per type / language
python src/evaluate.py score --file reports/eval_kb_sample.csv
```

Protocol used (rules in [reports/ANNOTATION_GUIDE.md](reports/ANNOTATION_GUIDE.md)):

- `label_a` (all 314 rows): LLM-assisted pre-labels (`eval_sample_claude.csv`), reviewed and corrected by one
  team member.
- `label_b` (blind subset of 108, `eval_subset_B.csv`): labelled independently by the other member.
- Disagreements are discussed; the agreed value is written to `label_b` in `eval_sample.csv`, or `ok` at the
  start of `note` marks a disputed triple as correct.
- Kappa uses the **original** blind labels in `eval_subset_B.csv`; precision uses the final labels.
  The weighted precision re-weights each relation type by its share in the graph (`eval_strata.json`).

> **Do not re-run `sample` / `sample-kb`**: they overwrite the labelled files.

---

### Step 8 — Chatbot (GraphRAG, multi-hop questions)

```powershell
docker compose --profile chatbot up -d                       # Neo4j + Ollama
docker exec ollama-diplomacy ollama pull qwen3.5:4b          # once, ~3 GB
python src/webapp/server.py                                  # web interface on http://127.0.0.1:8000
python src/ask.py "Nước nào vừa trừng phạt Nga vừa viện trợ quân sự cho Ukraine?"
python src/ask.py --no-llm --verbose "Ai đã gặp cả Putin và Zelensky?"   # no model; prints the plan and the Cypher
```

Without an NVIDIA GPU, delete the `deploy:` block of the `ollama` service in `docker-compose.yml` first; the model then runs on
the CPU. Neo4j needs one to two minutes after `docker compose up`; the server waits for it. If Ollama starts after the server,
the server finds the model at the next question. `--no-llm` runs without the model (keyword planner, template answers),
`--port` changes the port.

#### Demo on another machine

The machine with the GPU runs everything; the demo machine (projector, classroom PC, phone) only needs a browser on the same
Wi-Fi or hotspot:

```powershell
python src/webapp/record_demo.py                       # before the demo: run the questions in data/demo/questions.txt once
python src/webapp/server.py --host 0.0.0.0 --demo      # prints the address to open, e.g. http://192.168.1.23:8000
```

Windows asks once whether Python may accept connections: allow it for private networks. `--demo` replays the recorded
questions at once, with the same stages, graph and citations, and marks them "Đã chạy trước, ngày …"; every other question
runs live (8–25 s); a recorded question also matches when it is typed without tone marks. If the model stops answering,
a live question falls back to the keyword planner after 30 s (`CHAT_TIMEOUT`). The recorded answers were made by the same pipeline; record them again after the graph or the chatbot
changes (`record_demo.py "Câu hỏi?"` adds or re-records one question).

Before the demo: restart the laptop and keep only Docker Desktop, the terminal and a browser open (Docker / Ollama stopped
answering twice on the 16 GB laptop while much else was running), start the containers, and ask one new question so the model
is loaded on the GPU before the audience is watching (the first question after a restart takes ~25 s).

The web interface has three tabs:

- **Hỏi đáp** (chat): sample questions (each one was checked to give a grounded answer), the answer with numbered citations and the result list from the graph. On the right the
  reasoning graph is drawn step by step ("Xem lại từng bước" replays it); clicking a number opens the news sentences behind that
  edge, and the plan and its Cypher queries are shown below the graph. Before the first question, and for rankings, it shows the
  60 nodes with the highest PageRank. The line between chat and graph can be dragged (double-click: default width).
- **Khám phá mạng** (explorer): the strongest nodes, filtered by relation, node type, community, number of news sentences or core.
- **Phân tích mạng** (analysis): the results of step 6.

Clicking a node anywhere, or searching for it at the top, opens its portrait: ranks, offices, main partners, news sentences per
year and the latest news. Its quick-ask buttons depend on the node type (a person: met, visited, phoned; a country:
relation with Việt Nam, visitors, agreements; an organization: members; an event: attendees) and only appear for relations the
node has at least two edges of, so they do not lead to empty answers.

Running needs no Node.js, because the built page is in the repository. To change the interface (Node.js 22 or newer):

```powershell
cd web
npm install
npm run dev      # live preview on http://localhost:5173, with server.py running
npm run build    # writes src/webapp/static/
```

Styling uses Tailwind classes in the components. Colours are set once in `web/src/style.css`: light tokens for the page, dark ones
for the graph area (class `dark`), and node colours checked for colour blindness. Tabs, selects, the switch, tooltips and the
portrait panel are Radix UI primitives, so they work with the keyboard and screen readers. `/` focuses the search box.

1. **Entity linking** (`linker.py`): names, titles ("Tổng thống Mỹ" in the year of the question), misspelled surnames and
   text without tone marks are mapped to graph nodes with the dictionary of step 3.
2. **Plan** (`plan.py`): the model (≤ 9B parameters) restates the question and writes statements such as `["x","SANCTIONED","E1"]`
   (x = the answer, y / z = intermediate nodes), or asks for a path, pair, profile, ranking or community. The output is constrained
   to closed lists, so it cannot invent nodes or Cypher. Code turns the statements into up to 3 chains of up to 3 hops, corrects
   directions that the word order or the node types rule out, and retries once if an action of the question is missing;
   if there is still no valid plan, a keyword planner takes over.
3. **Traversal** (`graph.py`): one parameterised, read-only Cypher query per hop. An action of a person also counts for the country
   or organization the person led on that date.
4. **Answer** (`engine.py`): the result list comes from the graph, every relation with its news sentence and URL. For multi-hop
   and path questions the first sentence comes from the graph too, and the model words one example chain. For the others it writes a short summary. Titles before names are removed; every
   sentence must cite a fact, so uncited sentences and sentences that name other entities, years or counts are dropped, and an
   answer without any citation is written once more. If what is left still fails the check (unknown facts, other entities,
   wrong counts, a denial of the result), the list alone is the answer. If the model does not answer in time (`CHAT_TIMEOUT`),
   the keyword planner and the list take over.

Times in questions refer to the publication date of the news, not to the event itself.
The model server is set with `CHAT_BASE_URL`, `CHAT_MODEL` and `CHAT_API_KEY` in `.env`.
Known limits: some extracted relations are wrong (precision in step 7), and the summaries of questions that are not multi-hop
can be worded imprecisely; the result list below them comes from the graph.

### Step 9 — Chatbot evaluation

```powershell
python src/eval_chatbot.py                  # dev split  -> reports/chatbot_eval_dev.json, .md
python src/eval_chatbot.py --split test     # held out   -> reports/chatbot_eval_test.json, .md
python src/eval_chatbot.py --split test --answers   # also let the model write the answers and count uncited sentences
python src/eval_chatbot.py --split test --answers --loose   # the same, keeping uncited sentences (as before)  -> *_loose.json, .md
python src/eval_chatbot.py --split test --english   # the test questions asked in English  -> reports/chatbot_eval_test_en.json, .md
```

90 questions with hand-written gold plans; the answer set of each planner is compared with that of the gold plan. The prompt and
the repairs were tuned on the 56 dev questions only. The 34 test questions were written before that tuning and were never used to tune it. Last run on 6 December 2026
(the first run, on 3 December, gave 94%; one SNA ranking question became right after later code changes to the keyword planner,
which the model falls back to for that question):

| Same answer set as the gold plan | dev (tuned on) | test (held out) |
|---|---|---|
| Keyword planner | 70% | 59% |
| qwen3.5:4b | 100% | **97%** (33 / 34) |
| qwen3.5:4b, 2–3 hop questions only | 13 / 13 | **9 / 9** (keyword planner: 0 / 9) |

The summary written by the model is checked against the facts: names, years and numbers that are not in the facts reject
it, and since 6 December 2026 every sentence must cite a fact. Uncited sentences and sentences that fail the check are dropped,
and an answer without any citation is written once more. On the test split (`--answers`):

| Summary by the model | before (`--loose`) | now |
|---|---|---|
| Answers written by the model (the rest use the template) | 30 / 34 | 31 / 34 |
| Sentences without a citation | 15 of 61 | 3 of 51 (one ranking by PageRank, which has no news sentences to cite) |

The dropped sentences were mostly the model's own additions, e.g. "Antony Blinken, Emmanuel Macron, ... đều từng gặp cả hai
người này nhưng không phải cùng một thời điểm", which the facts do not support.

**Questions in English.** The 34 test questions translated to English
([data/eval/chatbot_questions_en.jsonl](data/eval/chatbot_questions_en.jsonl)), with the same gold plans and the same
prompt (all its examples are Vietnamese). Run on 9 December 2026:

| Same answer set as the gold plan (test, 34) | Vietnamese | English |
|---|---|---|
| Entity linking | 97% | 100% |
| Keyword planner | 59% | 56% (19 / 34) |
| qwen3.5:4b | 97% (33 / 34) | **88%** (30 / 34) |
| qwen3.5:4b, 3-hop questions | 3 / 3 | 3 / 3 |

The four errors: a relation read in the wrong direction ("Which countries sanctioned both Russia and Iran?"),
"foreign ministers of the G7 countries" read as a profile of G7, two hops in the wrong order, and "Who" narrowed to countries.
Results vary by about one question between runs. The summary is always written in Vietnamese.

This test found that **"China" was not linked** in English: Wikidata labels the country "People's Republic of China" with no
"China" alias, and names of 4 letters are kept only in capitals (acronyms), which drops Cuba, Peru, Laos, Oman and Fiji.
The chatbot linker now knows these names (`_SHORT` in `src/chatbot/linker.py`). The graph does not: preprocessing used the same
aliases, so all 213 relations of China come from Vietnamese news, although 5,649 English candidate sentences mention "China"
or "Beijing", and Iraq is not a node. The missing names (China, Beijing and the 4-letter countries Iraq, Cuba, Peru, Laos,
Oman, Fiji, Chad, Mali, Togo) are now in `manual_aliases.csv` and the alias files; the graph changes only after `preprocess.py`
and a new extraction run (`src/enrich/slm.py extract` with the local model needs no API quota);
until then China is under-ranked in the SNA results.

Both splits were written by the same author as the code, so real users will probably see a lower rate.
It measures question understanding, not the correctness of the graph (step 7).

**End to end, against gold answers computed without the chatbot.** The gold plans above run on the same engine and graph
as the chatbot, so an error in either stays invisible (the missing EU / NATO memberships of the Netherlands and Denmark,
see step 1, did). `src/eval_gold.py` computes the answers of 31 more questions (8 one-hop, 4 with two conditions,
5 two-hop and 4 three-hop through memberships and offices, 4 paths, 3 rankings, 3 with a date filter) directly from
`data/graph/edges.json` in plain Python; `--gold-answers` asks the whole chatbot and scores the answers it returns:

```powershell
python src/eval_gold.py                     # -> data/eval/chatbot_gold_answers.jsonl (re-run after build_graph.py)
python src/eval_chatbot.py --gold-answers   # -> reports/chatbot_eval_gold.json, .md
```

Score = share of the 5 strongest gold answers (rankings: 3) found in the chatbot's answer list; the chatbot may list more,
because it also credits a leader's action to the country. A path scores 1 if it is as short as the shortest path and
passes only nodes of shortest paths.

### Step 10 — Second chatbot: Text2Cypher + GraphRAG (`app/`)

A lighter alternative to the step-8 chatbot: the SLM writes the Cypher itself (few-shot Text2Cypher with one repair
round, read-only guard and timeout), then the answer is grounded in shortest paths, the neighbourhood of the linked
entities and the evidence sentences closest to the question (bge-m3). One HTML page (`app/static/index.html`) shows the
chat, the subgraph behind each answer (vis-network), the generated Cypher and the cited news sentences.

```bash
python src/load_neo4j.py                    # metrics (pagerank, community, core_number) come from node_metrics.csv
python app/prepare.py                       # evidence vector index -> data/index/evidence.npz (needs Ollama + bge-m3)
uvicorn app.server:app --app-dir app --port 8001   # -> http://localhost:8001
python app/evaluate_chat.py                 # linking / Cypher / answer scores on app/eval_questions.json
python -m pytest tests                      # offline tests (fake Neo4j + fake LLM)
```

Model: `CHAT_MODEL` (default `qwen3:8b`) served by Ollama; `python app/prepare.py --gds` recomputes the metrics with
Neo4j GDS instead of using `node_metrics.csv`.

## Daily commands

```powershell
conda activate politics-network
docker compose up -d                       # start Neo4j
docker compose --profile chatbot up -d     # start Neo4j and Ollama
python src/webapp/server.py                # chatbot on http://127.0.0.1:8000 (Ctrl+C stops it)
python src/webapp/server.py --host 0.0.0.0 --demo   # demo: open from other machines, replay recorded questions
python src/webapp/record_demo.py           # re-record the demo answers after changing the graph or the chatbot
docker compose --profile chatbot stop      # stop both (data and model are kept)
9router -n -t               # (extraction only) run 9router in the tray
```
