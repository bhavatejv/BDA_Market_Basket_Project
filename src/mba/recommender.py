"""Rule-based "frequently bought together" recommender + offline evaluation.

Scoring: for a basket B, every rule A -> c with A a subset of B and c not in B
fires for c. A candidate's score is max(best confidence P(c|A), prior P(c)),
so rules only change the ranking when they carry more information than plain
popularity. If no rule fires, the result equals the popularity ranking
(cold-start fallback).

Evaluation (the paper mentions "data splitting for evaluation" but does not
report it, so we add it): a temporal split - rules are mined on the earliest
80% of transactions and tested on the latest 20%. For each test basket with
at least 2 items one item is hidden at random (seed 42) and we check whether
it appears in the top-k recommendations computed from the remaining items
(Hit-Rate@k). The baseline recommends the k most popular items.
"""
from __future__ import annotations

import random
from collections import defaultdict
from typing import Dict, Iterable, List, Sequence

import pandas as pd


class RuleRecommender:
    def __init__(self, rules: pd.DataFrame, popularity: Dict[str, float]):
        self.popular = sorted(popularity, key=lambda i: (-popularity[i], i))
        self.popularity = popularity
        # index rules by their antecedent itemset
        self.by_antecedent: Dict[frozenset, List[tuple]] = defaultdict(list)
        for r in rules.itertuples():
            self.by_antecedent[frozenset(r.antecedent_items)].append(
                (r.consequent, float(r.confidence), float(r.lift))
            )
        self.max_ante = max((len(a) for a in self.by_antecedent), default=0)

    def recommend(self, basket: Iterable[str], k: int = 5, with_scores: bool = False):
        """Score(c) = max(confidence of every fired rule A -> c, support(c)).

        Confidence is P(c | A); support is the prior P(c). Taking the larger
        of the two means a weak rule never pushes a candidate below what plain
        popularity would give it, and a strong rule always lifts it above.
        Returns [(item, score, lift, reason)]."""
        basket = set(basket)
        best: Dict[str, tuple] = {}
        for ante, outs in self.by_antecedent.items():
            if ante <= basket:
                for c, conf, lift in outs:
                    if c in basket:
                        continue
                    if c not in best or (conf, lift) > best[c][:2]:
                        best[c] = (conf, lift, " | ".join(sorted(ante)))
        scored = []
        for c, (conf, lift, ante) in best.items():
            prior = self.popularity.get(c, 0.0)
            if conf >= prior:
                scored.append((c, conf, lift, f"rule: {ante} -> {c}"))
            else:
                scored.append((c, prior, None, "popularity"))
        # popular items act as candidates too (only the top ones can matter)
        for item in self.popular[: k + len(basket) + 5]:
            if item not in basket and item not in best:
                scored.append((item, self.popularity[item], None, "popularity"))
        scored.sort(key=lambda r: (-r[1], -(r[2] or 0), r[0]))
        recs = scored[:k]
        return recs if with_scores else [r[0] for r in recs]

    def rule_fired(self, basket: Iterable[str]) -> bool:
        basket = set(basket)
        return any(ante <= basket for ante in self.by_antecedent)


def evaluate(
    train_tx: Sequence[Sequence[str]],
    test_tx: Sequence[Sequence[str]],
    rules: pd.DataFrame,
    ks=(1, 3, 5, 10),
    seed: int = 42,
):
    n = len(train_tx)
    counts: Dict[str, int] = defaultdict(int)
    for t in train_tx:
        for i in set(t):
            counts[i] += 1
    popularity = {i: c / n for i, c in counts.items()}
    rec = RuleRecommender(rules, popularity)
    rng = random.Random(seed)
    kmax = max(ks)
    hits_rule = {k: 0 for k in ks}
    hits_pop = {k: 0 for k in ks}
    fired = 0
    evaluated = 0
    for t in test_tx:
        t = sorted(set(t))
        if len(t) < 2:
            continue
        hidden = rng.choice(t)
        visible = [i for i in t if i != hidden]
        recs = rec.recommend(visible, kmax, with_scores=True)
        if any(r[3].startswith("rule") for r in recs):
            fired += 1
        rec_items = [r[0] for r in recs]
        pop_items = [i for i in rec.popular if i not in visible][:kmax]
        for k in ks:
            hits_rule[k] += hidden in rec_items[:k]
            hits_pop[k] += hidden in pop_items[:k]
        evaluated += 1
    rows = []
    for k in ks:
        rows.append(
            {
                "k": k,
                "hit_rate_rules": hits_rule[k] / evaluated if evaluated else 0,
                "hit_rate_popularity": hits_pop[k] / evaluated if evaluated else 0,
            }
        )
    df = pd.DataFrame(rows)
    df["relative_gain"] = df["hit_rate_rules"] / df["hit_rate_popularity"] - 1
    return df, {
        "test_baskets_evaluated": evaluated,
        "baskets_where_a_rule_fired": fired,
        "rule_coverage": fired / evaluated if evaluated else 0,
    }
