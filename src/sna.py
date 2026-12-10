"""Step 6b - Social network analysis: small world, node ranking, communities and network core.

data/graph/{nodes,edges}.json  ->  reports/sna.json, reports/sna.md, reports/figures/sna_*.png,
                                   data/graph/node_metrics.csv (one row per node, for the application)

Two views of the network are analysed:
  full        all 16 relation types, undirected (the network as built)
  diplomatic  only the 11 action types extracted from the news (no Wikidata / Agreement / Event edges)

Usage:
    python src/sna.py
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from itertools import combinations

import networkx as nx
import numpy as np
from scipy.sparse.csgraph import shortest_path
from scipy.stats import spearmanr

from stats import DIPLO, FIG, GRAPH, GRID, INK, INK2, REP, SERIES, SURFACE, diplomatic_digraph, louvain_runs, plt

N_RANDOM = 20   # random graphs per null model
N_SEEDS = 20    # Louvain runs (same as stats.py)
VIETNAM = "Q881"
LAYOUT_SEED = 3  # readable layout of the core figure


# ---------------------------------------------------------------- small world
def distances(G: nx.Graph) -> np.ndarray:
    """All pairwise hop distances (u < v) in the largest connected component."""
    lcc = G.subgraph(max(nx.connected_components(G), key=len))
    d = shortest_path(nx.to_scipy_sparse_array(lcc, weight=None, format="csr"), unweighted=True, directed=False)
    return d[np.triu_indices_from(d, k=1)].astype(int)


def small_world(G: nx.Graph) -> dict:
    """Exact L and C against two null models: Erdos-Renyi G(n, m) and degree-preserving rewiring."""
    lcc = nx.Graph(G.subgraph(max(nx.connected_components(G), key=len)).edges())
    n, m = lcc.number_of_nodes(), lcc.number_of_edges()
    d = distances(lcc)
    L, C = float(d.mean()), nx.average_clustering(lcc)
    out = {"nodes": n, "edges": m, "avg_degree": round(2 * m / n, 3), "L": round(L, 4), "diameter": int(d.max()),
           "C": round(C, 4), "ln_n_over_ln_k": round(math.log(n) / math.log(2 * m / n), 3),
           "share_within_3_hops": round(float((d <= 3).mean()), 4),
           "distance_hist": {int(k): int(v) for k, v in sorted(Counter(d.tolist()).items())}}
    for kind in ("erdos_renyi", "same_degrees"):
        Ls, Cs, hist = [], [], Counter()
        for seed in range(N_RANDOM):
            if kind == "erdos_renyi":
                R = nx.gnm_random_graph(n, m, seed=seed)
            else:
                R = lcc.copy()
                nx.double_edge_swap(R, nswap=5 * m, max_tries=200 * m, seed=seed)
            dr = distances(R)
            Ls.append(float(dr.mean()))
            Cs.append(nx.average_clustering(R))
            hist.update(dr.tolist())
        Lr, Cr = float(np.mean(Ls)), float(np.mean(Cs))
        out[kind] = {"L": round(Lr, 4), "L_sd": round(float(np.std(Ls)), 4), "C": round(Cr, 4),
                     "C_sd": round(float(np.std(Cs)), 4), "L_ratio": round(L / Lr, 3), "C_ratio": round(C / Cr, 2),
                     "sigma": round((C / Cr) / (L / Lr), 2),
                     "distance_hist": {int(k): v / N_RANDOM for k, v in sorted(hist.items())}}
    return out


# ---------------------------------------------------------------- ranking
def ranks(score: dict) -> dict:
    return {q: i + 1 for i, q in enumerate(sorted(score, key=lambda q: (-score[q], q)))}


def rankings(edges: list[dict]) -> tuple[dict[str, dict], dict]:
    """Centralities on the diplomatic graph. PageRank here measures attention / involvement, not approval:
    being condemned counts as much as being supported."""
    D = diplomatic_digraph(edges)
    U = D.to_undirected()
    hubs, auth = nx.hits(D, max_iter=1000)
    scores = {
        "pagerank": nx.pagerank(D, weight=None),
        "pagerank_weighted": nx.pagerank(D, weight="weight"),
        "degree": dict(U.degree()),
        "betweenness": nx.betweenness_centrality(U),
        "hits_authority": auth,
        "hits_hub": hubs,
    }
    order = sorted(D)
    rho = {a: {b: round(float(spearmanr([scores[a][q] for q in order], [scores[b][q] for q in order])[0]), 3)
               for b in scores} for a in scores}
    by_lang = {}
    for lang in ("en", "vi"):
        by_lang[lang] = nx.pagerank(diplomatic_digraph(edges, lang), weight=None)
    # restart probability 0.5 keeps the walk near Vietnam (the usual 0.15 drifts to the global hubs)
    ppr = nx.pagerank(D, alpha=0.5, personalization={VIETNAM: 1.0}, weight="weight")
    ppr.pop(VIETNAM)
    return scores, {"spearman": rho, "by_lang": by_lang, "personalized_vietnam": ppr}


# ---------------------------------------------------------------- communities and core
def adjusted_rand(a: list[int], b: list[int]) -> float:
    c2 = lambda x: x * (x - 1) / 2  # noqa: E731
    nij = sum(c2(v) for v in Counter(zip(a, b)).values())
    ai, bj = sum(c2(v) for v in Counter(a).values()), sum(c2(v) for v in Counter(b).values())
    exp = ai * bj / c2(len(a))
    return (nij - exp) / ((ai + bj) / 2 - exp)


def communities(U: nx.Graph) -> tuple[list[set], dict]:
    """Best-modularity Louvain partition of N_SEEDS runs, plus how stable the runs are."""
    best, parts, mods = louvain_runs(U, N_SEEDS)
    order = list(U)
    labels = []
    for p in parts:
        of = {q: i for i, c in enumerate(p) for q in c}
        labels.append([of[q] for q in order])
    ari = [adjusted_rand(a, b) for a, b in combinations(labels, 2)]
    lpa = list(nx.community.asyn_lpa_communities(U, weight="weight", seed=42))
    info = {"runs": N_SEEDS, "modularity_best": round(max(mods), 4), "modularity_mean": round(float(np.mean(mods)), 4),
            "n_communities_range": [min(map(len, parts)), max(map(len, parts))],
            "ari_mean": round(float(np.mean(ari)), 3), "ari_min": round(min(ari), 3),
            "label_propagation": {"n_communities": len(lpa), "largest": max(map(len, lpa)),
                                  "modularity": round(nx.community.modularity(U, lpa, weight="weight"), 4)}}
    return best, info


def core_nodes(U: nx.Graph) -> tuple[dict, dict]:
    """k-core decomposition; the innermost core is the nucleus ("hat nhan") of the network."""
    core = nx.core_number(U)
    kmax = max(core.values())
    inner = U.subgraph([q for q in core if core[q] == kmax])
    touching = sum(1 for u, v in U.edges() if u in inner or v in inner)
    return core, {"k_max": kmax, "size": inner.number_of_nodes(), "share_of_nodes": round(len(inner) / len(U), 4),
                  "density": round(nx.density(inner), 4), "graph_density": round(nx.density(U), 5),
                  "share_of_edges_touching_core": round(touching / U.number_of_edges(), 4),
                  "members": sorted(inner, key=lambda q: (-U.degree(q), q)),
                  "shell_sizes": {int(k): v for k, v in sorted(Counter(core.values()).items())}}


# ---------------------------------------------------------------- figures
def plot_distances(sw: dict, fname: str) -> None:
    real, rand = sw["distance_hist"], sw["erdos_renyi"]["distance_hist"]
    xs = sorted(set(real) | set(rand))
    fig, ax = plt.subplots(figsize=(6.6, 3.8))
    for i, (h, lab) in enumerate(((real, "Full network"), (rand, "Random graph (same n, m)"))):
        ys = [100 * h.get(x, 0) / sum(h.values()) for x in xs]
        bars = ax.bar([x + (i - 0.5) * 0.4 for x in xs], ys, width=0.37, color=SERIES[i], label=lab)
        for b, y in zip(bars, ys):
            if y >= 1:
                ax.text(b.get_x() + b.get_width() / 2, y + 0.8, f"{y:.0f}", ha="center", fontsize=8, color=INK2)
    ax.grid(axis="x", visible=False)
    ax.set_axisbelow(True)
    ax.set_xticks(xs)
    ax.set_xlabel("shortest path length (hops)")
    ax.set_ylabel("share of node pairs (%)")
    ax.set_title("How far apart are two entities?", loc="left", pad=26)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, borderaxespad=0.2)
    fig.savefig(FIG / fname)
    plt.close(fig)


def plot_core(U: nx.Graph, core: dict, name: dict, label: dict, fname: str) -> None:
    inner = nx.Graph()
    inner.add_nodes_from(core["members"])  # fixed node order -> reproducible layout
    inner.add_edges_from(sorted(tuple(sorted(e)) for e in U.subgraph(core["members"]).edges()))
    pos = nx.spring_layout(inner, weight=None, seed=LAYOUT_SEED, k=1.5, iterations=400)
    kinds = [k for k in ("Country", "Person", "Organization") if any(label[q] == k for q in inner)]
    fig, ax = plt.subplots(figsize=(13, 7.5))
    nx.draw_networkx_edges(inner, pos, ax=ax, edge_color=GRID, width=0.7)
    for i, kind in enumerate(kinds):
        qs = [q for q in inner if label[q] == kind]
        nx.draw_networkx_nodes(inner, pos, nodelist=qs, ax=ax, node_color=SERIES[i], edgecolors=SURFACE, linewidths=1.5,
                               node_size=[40 + 1.6 * U.degree(q) for q in qs], label=kind)
    for q, (x, y) in pos.items():
        ax.annotate(name[q], (x, y), xytext=(0, 5 + math.sqrt(40 + 1.6 * U.degree(q)) / 2), textcoords="offset points",
                    ha="center", fontsize=8, color=INK,
                    bbox={"boxstyle": "square,pad=0.05", "fc": SURFACE, "ec": "none", "alpha": 0.75})
    ax.set_title(f"Innermost core of the diplomatic network: {len(inner)} entities, each linked to at least "
                 f"{core['k_max']} others in the core", loc="left", fontsize=10)
    leg = ax.legend(frameon=False, loc="lower left", ncol=3, bbox_to_anchor=(0, -0.05))
    for h in leg.legend_handles:
        h.set_sizes([60])
    ax.margins(0.08)
    ax.axis("off")
    fig.savefig(FIG / fname)
    plt.close(fig)


def main() -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    nodes = json.loads((GRAPH / "nodes.json").read_text(encoding="utf-8"))
    edges = json.loads((GRAPH / "edges.json").read_text(encoding="utf-8"))
    name, label = {n["id"]: n["name"] for n in nodes}, {n["id"]: n["label"] for n in nodes}

    full = nx.Graph()
    full.add_nodes_from(n["id"] for n in nodes)
    for e in edges:
        s, t = e["source"], e["target"]
        if s != t:
            full.add_edge(s, t, weight=e["weight"] + (full[s][t]["weight"] if full.has_edge(s, t) else 0))
    # undirected diplomatic view: edge weight = number of sentences between the two entities, in either direction
    diplo = nx.Graph()
    for e in edges:
        s, t = e["source"], e["target"]
        if e["type"] in DIPLO:
            diplo.add_edge(s, t, weight=e["weight"] + (diplo[s][t]["weight"] if diplo.has_edge(s, t) else 0))

    print("small world ...")
    sw = {"full": small_world(full), "diplomatic": small_world(diplo)}
    print("rankings ...")
    scores, extra = rankings(edges)
    rk = {k: ranks(v) for k, v in scores.items()}
    rk_lang = {k: ranks(v) for k, v in extra["by_lang"].items()}
    print("communities and core ...")
    comms, cinfo = communities(full)
    comm_of = {q: i + 1 for i, c in enumerate(comms) for q in c}
    core, kinfo = core_nodes(diplo)

    def top(score: dict, k: int = 15) -> list[dict]:
        return [{"id": q, "name": name[q], "type": label[q], "value": round(score[q], 5)}
                for q in sorted(score, key=lambda q: (-score[q], q))[:k]]

    # nucleus of every community: members with the most weighted links INSIDE the community
    cinfo["communities"] = []
    for i, c in enumerate(comms):
        sub = full.subgraph(c)
        inside = dict(sub.degree(weight="weight"))
        total = sum(full.degree(q, weight="weight") for q in c)
        cinfo["communities"].append({
            "id": i + 1, "size": len(c), "internal_weight_share": round(sum(inside.values()) / total, 3),
            "in_network_core": sum(core.get(q) == kinfo["k_max"] for q in c),
            "nucleus": [name[q] for q in sorted(c, key=lambda q: (-inside[q], q))[:5]]})

    res = {"small_world": sw,
           "ranking": {"spearman": extra["spearman"],
                       "top": {k: top(v) for k, v in scores.items()},
                       "top_by_language": {k: top(v, 10) for k, v in extra["by_lang"].items()},
                       "vietnam_rank": {"all": rk["pagerank"][VIETNAM], "en": rk_lang["en"].get(VIETNAM),
                                        "vi": rk_lang["vi"].get(VIETNAM)},
                       "personalized_vietnam": top(extra["personalized_vietnam"])},
           "communities": cinfo,
           "core": {**kinfo, "members": [{"id": q, "name": name[q], "type": label[q], "degree": diplo.degree(q)}
                                         for q in kinfo["members"]]}}
    (REP / "sna.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    with (GRAPH / "node_metrics.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "pagerank", "pagerank_rank", "betweenness", "betweenness_rank", "diplo_degree", "degree_rank",
                    "core_number", "in_core", "community"])
        for n in nodes:
            q = n["id"]
            if q in scores["pagerank"]:
                w.writerow([q, f"{scores['pagerank'][q]:.8f}", rk["pagerank"][q], f"{scores['betweenness'][q]:.8f}",
                            rk["betweenness"][q], scores["degree"][q], rk["degree"][q], core[q],
                            int(core[q] == kinfo["k_max"]), comm_of[q]])
            else:  # only structural / agreement / event edges: no diplomatic centrality
                w.writerow([q, "", "", "", "", 0, "", 0, 0, comm_of[q]])

    # ---------------- markdown
    md = ["# Social network analysis", "", "## Small world", "",
          "| Network | n | m | L (exact) | Diameter | C | L random | C random | sigma | L same degrees | C same degrees |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, v in sw.items():
        er, sd = v["erdos_renyi"], v["same_degrees"]
        md.append(f"| {k} | {v['nodes']} | {v['edges']} | {v['L']} | {v['diameter']} | {v['C']} | {er['L']} | {er['C']} "
                  f"| {er['sigma']} | {sd['L']} | {sd['C']} |")
    md += ["", "sigma = (C / C random) / (L / L random) > 1 means small world. Use the diplomatic row as the main evidence: "
           "in the full graph most Agreement / Event nodes have exactly two parties that are also linked to each other, "
           "so their clustering is 1 by construction and C is inflated. In the diplomatic graph C is about the same as "
           "in random graphs with the same degrees, i.e. the clustering comes from the hubs."]
    md += ["", "## Ranking (diplomatic graph)", "", "| # | " + " | ".join(scores) + " |", "|---|" + "---|" * len(scores)]
    for i in range(15):
        md.append(f"| {i + 1} | " + " | ".join(res["ranking"]["top"][k][i]["name"] for k in scores) + " |")
    md += ["", "Spearman correlation of the rankings", "", "| | " + " | ".join(scores) + " |", "|---|" + "---|" * len(scores)]
    md += [f"| {a} | " + " | ".join(str(extra["spearman"][a][b]) for b in scores) + " |" for a in scores]
    md += ["", f"PageRank of Vietnam: {res['ranking']['vietnam_rank']} (en / vi = only sentences of that language)", "",
           "Closest to Vietnam (personalized PageRank): "
           + ", ".join(r["name"] for r in res["ranking"]["personalized_vietnam"]),
           "", "## Communities (full graph, Louvain)", "",
           f"Best of {N_SEEDS} runs: modularity {cinfo['modularity_best']}; agreement between runs: ARI "
           f"{cinfo['ari_mean']} (min {cinfo['ari_min']}).", "",
           "| Community | Size | Internal links | In network core | Nucleus |", "|---|---|---|---|---|"]
    md += [f"| C{c['id']} | {c['size']} | {100 * c['internal_weight_share']:.0f}% | {c['in_network_core']} "
           f"| {', '.join(c['nucleus'])} |" for c in cinfo["communities"]]
    md += ["", "## Network core (k-core of the diplomatic graph)", "",
           f"k = {kinfo['k_max']}, {kinfo['size']} entities ({100 * kinfo['share_of_nodes']:.1f}% of nodes), density "
           f"{kinfo['density']} (whole graph {kinfo['graph_density']}); "
           f"{100 * kinfo['share_of_edges_touching_core']:.0f}% of all links touch the core.", "",
           ", ".join(name[q] for q in kinfo["members"])]
    (REP / "sna.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    plot_distances(sw["full"], "sna_path_lengths.png")
    plot_core(diplo, kinfo, name, label, "sna_core.png")
    print("\n".join(md))
    print("-> reports/sna.json, reports/sna.md, reports/figures/sna_*.png, data/graph/node_metrics.csv")


if __name__ == "__main__":
    main()
