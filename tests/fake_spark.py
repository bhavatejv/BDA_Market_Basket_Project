"""A tiny in-process stand-in for the parts of the PySpark RDD API used by
src/mba/spark_algorithms.py. It lets the distributed logic (partitioning,
broadcast, per-partition counting, reduceByKey) be unit-tested without a JVM.
It is NOT used by the real pipeline."""
from collections import defaultdict


class Broadcast:
    def __init__(self, value):
        self.value = value


class FakeRDD:
    def __init__(self, partitions):
        self.partitions = [list(p) for p in partitions]

    # transformations
    def map(self, f):
        return FakeRDD([[f(x) for x in p] for p in self.partitions])

    def flatMap(self, f):
        return FakeRDD([[y for x in p for y in f(x)] for p in self.partitions])

    def filter(self, f):
        return FakeRDD([[x for x in p if f(x)] for p in self.partitions])

    def mapPartitions(self, f):
        return FakeRDD([list(f(iter(p))) for p in self.partitions])

    def mapValues(self, f):
        return self.map(lambda kv: (kv[0], f(kv[1])))

    def _shuffle(self):
        n = len(self.partitions)
        out = [defaultdict(list) for _ in range(n)]
        for p in self.partitions:
            for k, v in p:
                out[hash(k) % n][k].append(v)
        return out

    def reduceByKey(self, f):
        parts = []
        for d in self._shuffle():
            part = []
            for k, vs in d.items():
                acc = vs[0]
                for v in vs[1:]:
                    acc = f(acc, v)
                part.append((k, acc))
            parts.append(part)
        return FakeRDD(parts)

    def groupByKey(self):
        return FakeRDD([[(k, iter(vs)) for k, vs in d.items()] for d in self._shuffle()])

    def zipWithIndex(self):
        i, parts = 0, []
        for p in self.partitions:
            part = []
            for x in p:
                part.append((x, i))
                i += 1
            parts.append(part)
        return FakeRDD(parts)

    def cache(self):
        return self

    # actions
    def collect(self):
        return [x for p in self.partitions for x in p]

    def collectAsMap(self):
        return dict(self.collect())

    def count(self):
        return sum(len(p) for p in self.partitions)


class FakeContext:
    def __init__(self, parallelism=4):
        self.defaultParallelism = parallelism

    def parallelize(self, data, n=None):
        n = n or self.defaultParallelism
        data = list(data)
        return FakeRDD([data[i::n] for i in range(n)])

    def broadcast(self, v):
        return Broadcast(v)
