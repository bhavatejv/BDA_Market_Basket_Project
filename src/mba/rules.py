"""Association-rule generation and interestingness measures.

Measures follow equations (1)-(4) of the reference paper, plus two extra
measures (leverage, conviction) that are standard in the literature:

    support(A->B)    = count(A u B) / N
    confidence(A->B) = support(A u B) / support(A)
    lift(A->B)       = confidence(A->B) / support(B)
    leverage(A->B)   = support(A u B) - support(A) * support(B)
    conviction(A->B) = (1 - support(B)) / (1 - confidence(A->B))

Like Spark MLlib's FPGrowth.associationRules, rules have a single-item
consequent, so local and Spark outputs are directly comparable.
"""
from __future__ import annotations

from itertools import combinations
from typing import Dict, FrozenSet

import pandas as pd

Itemsets = Dict[FrozenSet[str], int]


def itemsets_to_frame(itemsets: Itemsets, n_transactions: int) -> pd.DataFrame:
    rows = [
        {
            "itemset": " | ".join(sorted(s)),
            "items": sorted(s),
            "length": len(s),
            "count": c,
            "support": c / n_transactions,
        }
        for s, c in itemsets.items()
    ]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values(["support", "itemset"], ascending=[False, True]).reset_index(
        drop=True
    )


def generate_rules(
    itemsets: Itemsets,
    n_transactions: int,
    min_confidence: float = 0.0,
    min_lift: float = 0.0,
) -> pd.DataFrame:
    rows = []
    for itemset, count in itemsets.items():
        if len(itemset) < 2:
            continue
        sup_ab = count / n_transactions
        for consequent in itemset:
            antecedent = itemset - {consequent}
            a_count = itemsets.get(antecedent)
            b_count = itemsets.get(frozenset([consequent]))
            if a_count is None or b_count is None:  # cannot happen (closure)
                continue
            sup_a = a_count / n_transactions
            sup_b = b_count / n_transactions
            conf = sup_ab / sup_a
            if conf < min_confidence:
                continue
            lift = conf / sup_b
            if lift < min_lift:
                continue
            conviction = float("inf") if conf >= 1 else (1 - sup_b) / (1 - conf)
            rows.append(
                {
                    "antecedent": " | ".join(sorted(antecedent)),
                    "consequent": consequent,
                    "antecedent_items": sorted(antecedent),
                    "rule_length": len(itemset),
                    "support": sup_ab,
                    "antecedent_support": sup_a,
                    "consequent_support": sup_b,
                    "confidence": conf,
                    "lift": lift,
                    "leverage": sup_ab - sup_a * sup_b,
                    "conviction": conviction,
                    "count": count,
                }
            )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values(
        ["lift", "confidence", "antecedent", "consequent"],
        ascending=[False, False, True, True],
    ).reset_index(drop=True)
