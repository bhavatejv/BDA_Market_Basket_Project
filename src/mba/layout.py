"""Store-layout / catalogue-layout optimisation from association rules.

The paper (Sec. IV, Fig. 3) groups items that pass the confidence criterion
and places them beside each other. We make that step algorithmic and
measurable:

1. Build an undirected product graph: nodes = products in the rule set,
   edge weight = lift of the strongest rule between the two products.
2. Partition the graph into zones (aisles / catalogue pages) with Louvain
   community detection (modularity maximisation, weighted by lift).
3. Inside each zone order products on the shelf with a greedy
   "strongest-neighbour-next" walk starting from the zone's anchor
   (highest-support product), so strongly associated products are adjacent.
4. Evaluate: share of co-purchase pairs (weighted by co-occurrence count)
   that fall inside one zone, versus a random layout with identical zone
   sizes (mean of 200 random shuffles).
"""
from __future__ import annotations

import random
from typing import Dict, List

import networkx as nx
import pandas as pd


def build_product_graph(rules: pd.DataFrame, supports: Dict[str, float]) -> nx.Graph:
    g = nx.Graph()
    pair_rules = rules[rules["rule_length"] == 2]
    for r in pair_rules.itertuples():
        a, b = r.antecedent, r.consequent
        w = float(r.lift)
        if g.has_edge(a, b):
            if w > g[a][b]["weight"]:
                g[a][b]["weight"] = w
            g[a][b]["count"] = max(g[a][b]["count"], int(r.count))
        else:
            g.add_edge(a, b, weight=w, count=int(r.count))
    for n in g.nodes:
        g.nodes[n]["support"] = supports.get(n, 0.0)
    return g


def _order_zone(g: nx.Graph, nodes: List[str]) -> List[str]:
    sub = g.subgraph(nodes)
    remaining = set(nodes)
    anchor = max(nodes, key=lambda n: (g.nodes[n]["support"], n))
    order = [anchor]
    remaining.discard(anchor)
    while remaining:
        last = order[-1]
        nbrs = [(sub[last][m]["weight"], m) for m in sub.neighbors(last) if m in remaining]
        if nbrs:
            nxt = max(nbrs)[1]
        else:  # jump to the remaining product most connected to anything placed
            def best_link(m):
                ws = [sub[m][p]["weight"] for p in order if sub.has_edge(m, p)]
                return (max(ws) if ws else 0.0, g.nodes[m]["support"], m)

            nxt = max(remaining, key=best_link)
        order.append(nxt)
        remaining.discard(nxt)
    return order


def optimise_layout(
    rules: pd.DataFrame,
    supports: Dict[str, float],
    pair_counts: Dict[frozenset, int],
    seed: int = 42,
    resolution: float = 1.0,
):
    """Returns (zones_df, metrics_dict, graph)."""
    g = build_product_graph(rules, supports)
    if g.number_of_nodes() == 0:
        return pd.DataFrame(), {}, g
    communities = nx.community.louvain_communities(
        g, weight="weight", resolution=resolution, seed=seed
    )
    communities = sorted(
        communities, key=lambda c: (-sum(supports.get(n, 0) for n in c), sorted(c)[0])
    )
    zone_of: Dict[str, int] = {}
    rows = []
    for zid, comm in enumerate(communities, start=1):
        order = _order_zone(g, list(comm))
        for n in order:
            zone_of[n] = zid
        sub = g.subgraph(comm)
        adj_lifts = [g[a][b]["weight"] for a, b in zip(order, order[1:]) if g.has_edge(a, b)]
        rows.append(
            {
                "zone": zid,
                "anchor": order[0],
                "n_products": len(order),
                "shelf_order": order,
                "zone_support": sum(supports.get(n, 0) for n in order),
                "mean_internal_lift": (
                    sum(d["weight"] for _, _, d in sub.edges(data=True)) / sub.number_of_edges()
                    if sub.number_of_edges()
                    else 0.0
                ),
                "adjacent_pairs_linked": f"{len(adj_lifts)}/{max(len(order) - 1, 0)}",
            }
        )
    zones = pd.DataFrame(rows)

    # ---- evaluation: how much co-purchase "traffic" stays inside a zone?
    products = list(zone_of)
    pset = set(products)
    relevant = {p: c for p, c in pair_counts.items() if p <= pset and len(p) == 2}
    total = sum(relevant.values())

    def within(assign):
        return sum(c for p, c in relevant.items() if len({assign[i] for i in p}) == 1)

    optimised = within(zone_of) / total if total else 0.0
    rng = random.Random(seed)
    labels = [zone_of[p] for p in products]
    rand_scores = []
    for _ in range(200):
        rng.shuffle(labels)
        rand_scores.append(within(dict(zip(products, labels))) / total if total else 0.0)
    random_mean = sum(rand_scores) / len(rand_scores)

    metrics = {
        "products_placed": len(products),
        "zones": len(zones),
        "modularity": nx.community.modularity(g, communities, weight="weight"),
        "copurchase_within_zone_optimised": optimised,
        "copurchase_within_zone_random": random_mean,
        "improvement_factor": optimised / random_mean if random_mean else None,
    }
    return zones, metrics, g
