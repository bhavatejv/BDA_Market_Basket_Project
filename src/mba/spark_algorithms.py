"""Distributed Apriori and Eclat on Spark RDDs.

(FP-Growth uses Spark MLlib's built-in parallel FP-Growth - PFP, Li et al.
2008 - see spark_pipeline.py.)

Both functions take an RDD of transactions (tuples of item labels) and an
absolute minimum support count and return dict[frozenset, int] - exactly the
format of the single-node versions in algorithms.py, so outputs can be
compared for equality.

Only RDD operations available since Spark 1.x are used (map, flatMap,
mapPartitions, reduceByKey, zipWithIndex, broadcast), so the code runs on
Spark 3.5 and 4.x.
"""
from __future__ import annotations

from itertools import combinations
from math import comb
from operator import add

from .algorithms import _apriori_gen, eclat_from_tidsets


# --------------------------------------------------------------------------
# Distributed Apriori: one Spark job per level.
#   driver   : candidate generation (join + prune), broadcast candidates
#   executors: count candidates in their partition (mapPartitions)
#   shuffle  : reduceByKey sums the partial counts
# --------------------------------------------------------------------------
def _count_partition(k, cand_bc):
    def count(rows):
        cands = cand_bc.value
        n_cand = len(cands)
        local = {}
        cand_sets = None
        for t in rows:
            if len(t) < k:
                continue
            if comb(len(t), k) <= n_cand:
                for sub in combinations(t, k):
                    if sub in cands:
                        local[sub] = local.get(sub, 0) + 1
            else:
                if cand_sets is None:
                    cand_sets = [(c, set(c)) for c in cands]
                ts = set(t)
                for c, cs in cand_sets:
                    if cs <= ts:
                        local[c] = local.get(c, 0) + 1
        return iter(local.items())

    return count


def spark_apriori(sc, tx_rdd, min_count, max_len=None, log=None):
    result = {}
    item_counts = (
        tx_rdd.flatMap(lambda t: set(t))
        .map(lambda i: (i, 1))
        .reduceByKey(add)
        .filter(lambda kv: kv[1] >= min_count)
        .collectAsMap()
    )
    for i, c in item_counts.items():
        result[frozenset([i])] = c
    freq_bc = sc.broadcast(set(item_counts))
    db = (
        tx_rdd.map(lambda t: tuple(sorted(set(t) & freq_bc.value)))
        .filter(lambda t: len(t) >= 2)
        .cache()
    )
    level = sorted((i,) for i in item_counts)
    k = 2
    while level and (max_len is None or k <= max_len):
        if k == 2:
            items = [t[0] for t in level]
            candidates = list(combinations(items, 2))
        else:
            candidates = _apriori_gen(level, k)
        if not candidates:
            break
        cand_bc = sc.broadcast(set(candidates))
        counts = (
            db.mapPartitions(_count_partition(k, cand_bc))
            .reduceByKey(add)
            .filter(lambda kv: kv[1] >= min_count)
            .collect()
        )
        if log:
            log(f"    apriori level {k}: {len(candidates)} candidates -> {len(counts)} frequent")
        level = [c for c, _ in counts]
        for c, n in counts:
            result[frozenset(c)] = n
        kk = k
        db = db.filter(lambda t, kk=kk: len(t) > kk)
        k += 1
    return result


# --------------------------------------------------------------------------
# Distributed Eclat (prefix-based equivalence classes, Zaki 2000):
#   1. build vertical tid-lists with a shuffle (item -> bitset of tids)
#   2. broadcast the frequent items' tid-bitsets
#   3. split the search space by first item (equivalence class) across
#      partitions; every executor runs depth-first Eclat on its classes
# --------------------------------------------------------------------------
def _to_bitset(tids):
    tids = list(tids)
    if not tids:
        return 0
    buf = bytearray(max(tids) // 8 + 1)
    for t in tids:
        buf[t >> 3] |= 1 << (t & 7)
    return int.from_bytes(bytes(buf), "little")


def spark_eclat(sc, tx_rdd, min_count, num_partitions=None, max_len=None):
    indexed = tx_rdd.zipWithIndex()  # (items, tid)
    vertical = (
        indexed.flatMap(lambda x: [(i, x[1]) for i in set(x[0])])
        .groupByKey()
        .mapValues(_to_bitset)
        .filter(lambda kv: kv[1].bit_count() >= min_count)
        .collectAsMap()
    )
    if not vertical:
        return {}
    tid_bc = sc.broadcast(vertical)
    # ascending support = the same item order eclat_from_tidsets uses;
    # deal classes round-robin so the expensive (early) classes are spread out
    order = sorted(vertical, key=lambda i: (vertical[i].bit_count(), i))
    p = num_partitions or sc.defaultParallelism
    p = max(1, min(p, len(order)))
    buckets = [order[j::p] for j in range(p)]

    def mine(bucket_iter):
        for bucket in bucket_iter:
            res = eclat_from_tidsets(tid_bc.value, min_count, max_len, prefix_items=bucket)
            for s, c in res.items():
                yield (tuple(sorted(s)), c)

    pairs = sc.parallelize(buckets, p).mapPartitions(mine).collect()
    return {frozenset(s): c for s, c in pairs}
