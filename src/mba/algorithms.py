"""
From-scratch implementations of the three frequent-itemset algorithms used in
the reference paper (Kumar et al., ICETITE 2024):

    * Apriori   - level-wise candidate generation + database scan (horizontal)
    * FP-Growth - FP-tree + recursive conditional pattern bases (no candidates)
    * Eclat     - depth-first search over vertical tid-sets (bitset intersection)

All three take the SAME input (a list of transactions, each an iterable of
item labels) and the SAME absolute minimum support count, and return the SAME
output format:

    dict[frozenset[str], int]   # itemset -> support count

This makes the comparison fair: identical data, identical thresholds,
identical (unbounded) itemset length, and the outputs can be checked for
equality (see tests/test_algorithms.py).
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from math import comb
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence

Itemsets = Dict[FrozenSet[str], int]


def min_count_from_support(min_support: float, n_transactions: int) -> int:
    """Convert a relative support threshold (0-1) to an absolute count."""
    import math

    return max(1, math.ceil(min_support * n_transactions - 1e-9))


# --------------------------------------------------------------------------
# Apriori
# --------------------------------------------------------------------------
def _apriori_gen(prev_level: List[tuple], k: int) -> List[tuple]:
    """Join + prune step. prev_level holds sorted (k-1)-tuples."""
    prev_set = set(prev_level)
    prev_sorted = sorted(prev_level)
    candidates = []
    # Group by common (k-2)-prefix so the join is linear in group size
    groups: Dict[tuple, List[tuple]] = defaultdict(list)
    for t in prev_sorted:
        groups[t[:-1]].append(t)
    for prefix, members in groups.items():
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                cand = members[i] + (members[j][-1],)
                # prune: every (k-1)-subset must be frequent (downward closure)
                if all(
                    cand[:m] + cand[m + 1 :] in prev_set for m in range(k - 2)
                ):
                    candidates.append(cand)
    return candidates


def apriori(
    transactions: Sequence[Iterable[str]],
    min_count: int,
    max_len: Optional[int] = None,
) -> Itemsets:
    """Classic Apriori (Agrawal & Srikant, 1994).

    Each level k scans the whole horizontal database once. Support counting
    uses a hash set of candidates: for every transaction we either enumerate
    its k-subsets (when that is cheaper) or test each candidate for inclusion.
    """
    result: Itemsets = {}

    # Level 1
    counts: Dict[str, int] = defaultdict(int)
    for t in transactions:
        for item in set(t):
            counts[item] += 1
    frequent_items = {i for i, c in counts.items() if c >= min_count}
    for i in frequent_items:
        result[frozenset([i])] = counts[i]

    # Database reduced to frequent items only (standard Apriori optimisation)
    db = [tuple(sorted(set(t) & frequent_items)) for t in transactions]
    db = [t for t in db if len(t) >= 2]

    level = sorted((i,) for i in frequent_items)
    k = 2
    while level and (max_len is None or k <= max_len):
        if k == 2:
            items = [t[0] for t in level]
            candidates = [(a, b) for a, b in combinations(items, 2)]
        else:
            candidates = _apriori_gen(level, k)
        if not candidates:
            break
        cand_counts = dict.fromkeys(candidates, 0)
        n_cand = len(candidates)
        cand_sets = None
        for t in db:
            if len(t) < k:
                continue
            if comb(len(t), k) <= n_cand:
                for sub in combinations(t, k):
                    if sub in cand_counts:
                        cand_counts[sub] += 1
            else:
                if cand_sets is None:
                    cand_sets = [(c, set(c)) for c in candidates]
                ts = set(t)
                for c, cs in cand_sets:
                    if cs <= ts:
                        cand_counts[c] += 1
        level = [c for c, n in cand_counts.items() if n >= min_count]
        for c in level:
            result[frozenset(c)] = cand_counts[c]
        # shrink the database: transactions shorter than k+1 can't contribute
        db = [t for t in db if len(t) > k]
        k += 1
    return result


# --------------------------------------------------------------------------
# FP-Growth
# --------------------------------------------------------------------------
class _FPNode:
    __slots__ = ("item", "count", "parent", "children", "link")

    def __init__(self, item, parent):
        self.item = item
        self.count = 0
        self.parent = parent
        self.children: Dict[str, "_FPNode"] = {}
        self.link: Optional["_FPNode"] = None


def _build_tree(weighted_paths, min_count):
    """Build an FP-tree from (path, count) pairs. Returns (header, order)."""
    counts: Dict[str, int] = defaultdict(int)
    for path, c in weighted_paths:
        for item in path:
            counts[item] += c
    freq = {i: c for i, c in counts.items() if c >= min_count}
    if not freq:
        return None, freq
    # global order: descending frequency, ties broken by name (deterministic)
    rank = {i: r for r, i in enumerate(sorted(freq, key=lambda x: (-freq[x], x)))}
    root = _FPNode(None, None)
    header: Dict[str, List[_FPNode]] = {i: [] for i in freq}
    for path, c in weighted_paths:
        ordered = sorted((i for i in path if i in freq), key=rank.__getitem__)
        node = root
        for item in ordered:
            child = node.children.get(item)
            if child is None:
                child = _FPNode(item, node)
                node.children[item] = child
                header[item].append(child)
            child.count += c
            node = child
    return header, freq


def _fp_mine(header, freq, suffix: tuple, min_count, result, max_len):
    # process items from least to most frequent
    for item in sorted(freq, key=lambda x: (freq[x], x)):
        new_set = suffix + (item,)
        result[frozenset(new_set)] = freq[item]
        if max_len is not None and len(new_set) >= max_len:
            continue
        # conditional pattern base for `item`
        cond_paths = []
        for node in header[item]:
            path = []
            p = node.parent
            while p is not None and p.item is not None:
                path.append(p.item)
                p = p.parent
            if path:
                cond_paths.append((path, node.count))
        if not cond_paths:
            continue
        c_header, c_freq = _build_tree(cond_paths, min_count)
        if c_header:
            _fp_mine(c_header, c_freq, new_set, min_count, result, max_len)


def fp_growth(
    transactions: Sequence[Iterable[str]],
    min_count: int,
    max_len: Optional[int] = None,
) -> Itemsets:
    """FP-Growth (Han, Pei & Yin, 2000): two database scans, then recursive
    mining of conditional FP-trees. No candidate generation."""
    weighted = [(set(t), 1) for t in transactions]
    header, freq = _build_tree(weighted, min_count)
    result: Itemsets = {}
    if header:
        _fp_mine(header, freq, tuple(), min_count, result, max_len)
    return result


# --------------------------------------------------------------------------
# Eclat
# --------------------------------------------------------------------------
def build_tidsets(transactions: Sequence[Iterable[str]]) -> Dict[str, int]:
    """Vertical layout: item -> bitset (Python int) of transaction ids."""
    tids: Dict[str, int] = defaultdict(int)
    for tid, t in enumerate(transactions):
        bit = 1 << tid
        for item in set(t):
            tids[item] |= bit
    return tids


def _eclat_rec(prefix: tuple, items: List[tuple], min_count, result, max_len):
    # items: list of (item, tidset, support) sharing `prefix`
    for i, (item_i, tid_i, sup_i) in enumerate(items):
        new_prefix = prefix + (item_i,)
        result[frozenset(new_prefix)] = sup_i
        if max_len is not None and len(new_prefix) >= max_len:
            continue
        suffix = []
        for item_j, tid_j, _ in items[i + 1 :]:
            inter = tid_i & tid_j
            s = inter.bit_count()
            if s >= min_count:
                suffix.append((item_j, inter, s))
        if suffix:
            _eclat_rec(new_prefix, suffix, min_count, result, max_len)


def eclat_from_tidsets(
    tidsets: Dict[str, int],
    min_count: int,
    max_len: Optional[int] = None,
    prefix_items: Optional[Iterable[str]] = None,
) -> Itemsets:
    """Run Eclat on a vertical database. If `prefix_items` is given, only the
    equivalence classes whose first item is in it are mined (this is how the
    Spark version splits the search space across executors)."""
    freq = [
        (i, t, t.bit_count()) for i, t in tidsets.items() if t.bit_count() >= min_count
    ]
    # ascending support order keeps intersections small (standard heuristic)
    freq.sort(key=lambda x: (x[2], x[0]))
    result: Itemsets = {}
    allowed = set(prefix_items) if prefix_items is not None else None
    for i, (item_i, tid_i, sup_i) in enumerate(freq):
        if allowed is not None and item_i not in allowed:
            continue
        result[frozenset([item_i])] = sup_i
        if max_len == 1:
            continue
        suffix = []
        for item_j, tid_j, _ in freq[i + 1 :]:
            inter = tid_i & tid_j
            s = inter.bit_count()
            if s >= min_count:
                suffix.append((item_j, inter, s))
        if suffix:
            _eclat_rec((item_i,), suffix, min_count, result, max_len)
    return result


def eclat(
    transactions: Sequence[Iterable[str]],
    min_count: int,
    max_len: Optional[int] = None,
) -> Itemsets:
    """Eclat (Zaki, 2000): depth-first search with tid-set intersection."""
    return eclat_from_tidsets(build_tidsets(transactions), min_count, max_len)


ALGORITHMS = {
    "Apriori": apriori,
    "FP-Growth": fp_growth,
    "Eclat": eclat,
}
