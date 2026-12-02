"""Correctness tests.  Run:  python -m pytest -q"""
import os
import random
import sys
from itertools import combinations

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_spark import FakeContext  # noqa: E402
from mba.algorithms import ALGORITHMS, min_count_from_support  # noqa: E402
from mba.layout import optimise_layout  # noqa: E402
from mba.recommender import RuleRecommender  # noqa: E402
from mba.rules import generate_rules  # noqa: E402
from mba.spark_algorithms import spark_apriori, spark_eclat  # noqa: E402

# Small hand-checkable grocery example: 8 transactions
SAMPLE_TRANSACTIONS = [
    ["Sugar", "Egg", "Rice", "Milk", "Tea", "Salt"],
    ["Cereal", "Sugar", "Milk", "Tea"],
    ["Salt", "Tea", "Rice", "Egg", "Oil"],
    ["Milk", "Rice", "Oil", "Tea", "Sugar"],
    ["Coffee", "Cereal", "Spices", "Nuts", "Sugar"],
    ["Tea", "Milk", "Coffee", "Oil"],
    ["Milk", "Tea", "Rice", "Egg", "Oil", "Sugar"],
    ["Cereal", "Salt", "Rice", "Tea", "Sugar", "Nuts"],
]


def brute_force(tx, min_count):
    items = sorted({i for t in tx for i in t})
    sets = [set(t) for t in tx]
    out = {}
    for k in range(1, len(items) + 1):
        found = False
        for c in combinations(items, k):
            n = sum(1 for t in sets if set(c) <= t)
            if n >= min_count:
                out[frozenset(c)] = n
                found = True
        if not found:
            break
    return out


def random_db(seed, n_tx=300, n_items=14, p=0.3):
    rng = random.Random(seed)
    items = [f"i{j:02d}" for j in range(n_items)]
    return [[i for i in items if rng.random() < p * (1 + (hash(i) % 3) / 3)] for _ in range(n_tx)]


@pytest.mark.parametrize("min_count", [2, 3, 4, 5])
def test_sample_all_algorithms_match_brute_force(min_count):
    expected = brute_force(SAMPLE_TRANSACTIONS, min_count)
    for name, algo in ALGORITHMS.items():
        assert algo(SAMPLE_TRANSACTIONS, min_count) == expected, name


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("min_count", [10, 25, 60])
def test_random_databases(seed, min_count):
    tx = random_db(seed)
    expected = brute_force(tx, min_count)
    for name, algo in ALGORITHMS.items():
        assert algo(tx, min_count) == expected, name


@pytest.mark.parametrize("parallelism", [1, 3, 7])
def test_spark_versions_match_local(parallelism):
    tx = [tuple(sorted(t)) for t in random_db(99, n_tx=400)]
    sc = FakeContext(parallelism)
    rdd = sc.parallelize(tx, parallelism)
    expected = ALGORITHMS["Eclat"](tx, 30)
    assert spark_apriori(sc, rdd, 30) == expected
    assert spark_eclat(sc, rdd, 30, parallelism) == expected


def test_min_count_rounding():
    assert min_count_from_support(0.01, 19773) == 198
    assert min_count_from_support(0.5, 10) == 5
    assert min_count_from_support(0.0001, 10) == 1


def test_rule_metrics_by_hand():
    # Milk appears in 5 of the 8 sample transactions, Tea in 7, {Milk, Tea} in 5
    its = ALGORITHMS["Apriori"](SAMPLE_TRANSACTIONS, 1)
    rules = generate_rules(its, 8)
    r = rules[(rules.antecedent == "Milk") & (rules.consequent == "Tea")].iloc[0]
    assert r.support == pytest.approx(5 / 8)
    assert r.confidence == pytest.approx(1.0)
    assert r.lift == pytest.approx(1.0 / (7 / 8))
    assert r.leverage == pytest.approx(5 / 8 - (5 / 8) * (7 / 8))


def test_recommender_prefers_strong_rule_over_popularity():
    its = ALGORITHMS["Eclat"](SAMPLE_TRANSACTIONS, 2)
    rules = generate_rules(its, 8, min_confidence=0.5, min_lift=1.0)
    pop = {i: sum(i in t for t in SAMPLE_TRANSACTIONS) / 8 for t in SAMPLE_TRANSACTIONS for i in t}
    rec = RuleRecommender(rules, pop)
    out = rec.recommend(["Egg"], k=3, with_scores=True)
    # Egg -> Rice has confidence 1.0 (3/3) which beats any prior
    assert out[0][0] == "Rice" and out[0][1] == pytest.approx(1.0)
    assert "Egg" not in [o[0] for o in out]


def test_layout_beats_random():
    # two clean clusters of co-purchased items
    tx = [["a", "b", "c"]] * 40 + [["x", "y", "z"]] * 40 + [["a", "x"]] * 3
    its = ALGORITHMS["FP-Growth"](tx, 3)
    rules = generate_rules(its, len(tx), 0.0, 0.0)
    sup = {next(iter(s)): c / len(tx) for s, c in its.items() if len(s) == 1}
    pairs = {s: c for s, c in its.items() if len(s) == 2}
    zones, m, _ = optimise_layout(rules, sup, pairs)
    assert m["zones"] == 2
    assert m["copurchase_within_zone_optimised"] > m["copurchase_within_zone_random"]
