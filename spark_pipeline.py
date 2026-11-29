"""
Apache Spark implementation of the market-basket workflow.

    spark-submit spark_pipeline.py                         # both datasets
    spark-submit spark_pipeline.py --dataset online_retail --partitions 8
    spark-submit spark_pipeline.py --scale-factors 1,2,4,8 # volume test
    python spark_pipeline.py ...                           # also works (pip pyspark)

What runs on Spark
  * ingestion of the raw CSV (gzip read natively), cleaning with the
    DataFrame API, basket construction with groupBy + collect_set
  * exploratory aggregates with Spark SQL (top items, monthly revenue)
  * FP-Growth  - Spark MLlib (parallel FP-Growth, PFP)
  * Apriori    - distributed level-wise counting on RDDs (src/mba/spark_algorithms.py)
  * Eclat      - distributed equivalence-class Eclat on RDDs
  * association rules (MLlib) + equality check of the three algorithms
  * optional scalability experiments: number of partitions and data volume

Outputs  -> results/<dataset>/spark/   (plain CSV + spark_metrics.json)
Small result tables are collected to the driver and written with pandas, which
avoids the Hadoop `winutils.exe` requirement that DataFrame.write has on Windows.

Tested target versions: PySpark 3.5.x and 4.x, Java 17.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time

import pandas as pd

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
# executors must use the same interpreter as the driver (important on Windows)
os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)

from pyspark.ml.fpm import FPGrowth  # noqa: E402
from pyspark.sql import SparkSession  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402
from pyspark.sql import types as T  # noqa: E402

from mba.algorithms import min_count_from_support  # noqa: E402
from mba.preprocessing import DATASETS  # noqa: E402
from mba.spark_algorithms import spark_apriori, spark_eclat  # noqa: E402


def log(msg):
    print(f"[spark {time.strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------
# session
# --------------------------------------------------------------------------
STACK = "512m"


def make_session(master: str, partitions: int, driver_memory: str):
    # Python workers must be able to `import mba` (used inside RDD functions).
    # In local mode they inherit PYTHONPATH from this process, so no file
    # shipping is needed - and SparkContext.addPyFile would require Hadoop's
    # winutils.exe on Windows.
    src = os.path.join(ROOT, "src")
    os.environ["PYTHONPATH"] = src + os.pathsep + os.environ.get("PYTHONPATH", "")
    spark = (
        SparkSession.builder.appName("MarketBasketAnalysis-CSE557")
        .master(master)
        .config("spark.sql.shuffle.partitions", str(partitions))
        .config("spark.default.parallelism", str(partitions))
        .config("spark.driver.memory", driver_memory)
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.ui.showConsoleProgress", "false")
        # MLlib FP-Growth serialises its FP-tree recursively; UCI invoices with
        # hundreds of frequent items make the tree deep enough to overflow the
        # default 1 MB Java thread stack (StackOverflowError). Use a large one.
        .config("spark.driver.extraJavaOptions", f"-Xss{STACK}")
        .config("spark.executor.extraJavaOptions", f"-Xss{STACK}")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    try:  # confirm the JVM really received the stack-size option
        args = spark.sparkContext._jvm.java.lang.management.ManagementFactory.getRuntimeMXBean().getInputArguments()
        xss = [str(a) for a in args if str(a).startswith("-Xss")]
        log(f"JVM thread stack option: {xss or 'NOT SET (default 1 MB)'}")
    except Exception:  # pragma: no cover
        pass
    if not master.startswith("local"):
        # on a real cluster, ship the src/mba package to the executors
        tmp = tempfile.mkdtemp()
        archive = shutil.make_archive(os.path.join(tmp, "mba"), "zip", src, "mba")
        spark.sparkContext.addPyFile(archive)
    return spark


def to_pandas(df):
    """Collect a small Spark DataFrame into pandas without Arrow/toPandas
    (PySpark 4.x warns that pandas >= 3 is not fully supported by toPandas)."""
    rows = df.collect()
    return pd.DataFrame([r.asDict() for r in rows], columns=df.columns)


# --------------------------------------------------------------------------
# ingestion + cleaning (mirrors src/mba/preprocessing.py step by step)
# --------------------------------------------------------------------------
RETAIL_SCHEMA = T.StructType(
    [
        T.StructField("InvoiceNo", T.StringType()),
        T.StructField("StockCode", T.StringType()),
        T.StructField("Description", T.StringType()),
        T.StructField("Quantity", T.IntegerType()),
        T.StructField("InvoiceDate", T.TimestampType()),
        T.StructField("UnitPrice", T.DoubleType()),
        T.StructField("CustomerID", T.StringType()),
        T.StructField("Country", T.StringType()),
    ]
)
GROCERY_SCHEMA = T.StructType(
    [
        T.StructField("Member_number", T.StringType()),
        T.StructField("Date", T.StringType()),
        T.StructField("itemDescription", T.StringType()),
    ]
)


def load_clean(spark, key):
    cfg = DATASETS[key]
    path = os.path.join(ROOT, cfg["file"])
    steps = []

    def step(name, before, after_df):
        after = after_df.count()
        steps.append({"step": name, "rows_before": before, "rows_removed": before - after,
                      "rows_after": after})
        return after

    if key == "online_retail":
        df = spark.read.csv(path, header=True, schema=RETAIL_SCHEMA,
                            timestampFormat="yyyy-MM-dd HH:mm:ss")
        n = df.count()
        steps.append({"step": "Raw invoice lines loaded", "rows_before": n, "rows_removed": 0,
                      "rows_after": n})
        df = df.filter(~F.upper(F.col("InvoiceNo")).startswith("C"))
        n = step("Remove cancelled invoices (InvoiceNo starts with 'C')", n, df)
        df = df.filter((F.col("Quantity") > 0) & (F.col("UnitPrice") > 0))
        n = step("Remove non-positive Quantity / UnitPrice", n, df)
        df = df.filter(F.col("Description").isNotNull())
        n = step("Remove missing product Description", n, df)
        df = df.filter(F.col("StockCode").rlike(r"^\d{5}"))
        n = step("Remove non-product codes (POST, DOT, M, BANK CHARGES, ...)", n, df)
        df = df.dropDuplicates()
        n = step("Remove exact duplicate lines", n, df)
        df = (
            df.withColumn("Item", F.upper(F.regexp_replace(F.trim("Description"), r"\s+", " ")))
            .withColumn("Revenue", F.col("Quantity") * F.col("UnitPrice"))
            .withColumn("TransactionID", F.col("InvoiceNo"))
            .withColumn("Date", F.col("InvoiceDate"))
        )
    else:
        df = spark.read.csv(path, header=True, schema=GROCERY_SCHEMA)
        n = df.count()
        steps.append({"step": "Raw purchase rows loaded", "rows_before": n, "rows_removed": 0,
                      "rows_after": n})
        df = df.dropna()
        n = step("Remove rows with missing values", n, df)
        df = df.dropDuplicates()
        n = step("Remove duplicate (member, date, item) rows", n, df)
        df = (
            df.withColumn("Item", F.lower(F.trim("itemDescription")))
            .withColumn("Date", F.to_timestamp("Date", "dd-MM-yyyy"))
            .withColumn("TransactionID",
                        F.concat_ws("_", "Member_number", F.date_format("Date", "yyyy-MM-dd")))
        )
    return df.cache(), steps


def build_baskets(df):
    return (
        df.groupBy("TransactionID")
        .agg(F.array_sort(F.collect_set("Item")).alias("items"), F.min("Date").alias("Date"))
        .withColumn("size", F.size("items"))
    )


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def timed(fn, repeats):
    times, out = [], None
    for _ in range(repeats):
        t = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t)
    return out, times


def save_pdf(pdf, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    pdf.to_csv(path, index=False)


def run_fpgrowth(baskets, min_sup, min_conf):
    fp = FPGrowth(itemsCol="items", minSupport=min_sup, minConfidence=min_conf)
    model = fp.fit(baskets.select("items"))
    itemsets = model.freqItemsets.collect()  # action -> forces the mining
    return model, {frozenset(r["items"]): int(r["freq"]) for r in itemsets}


# --------------------------------------------------------------------------
# main workflow per dataset
# --------------------------------------------------------------------------
def run_dataset(spark, key, args):
    cfg = DATASETS[key]
    out = os.path.join(ROOT, "results", key, "spark")
    os.makedirs(out, exist_ok=True)
    sc = spark.sparkContext
    min_sup, min_conf = cfg["min_support"], cfg["min_confidence"]
    log(f"=== {cfg['title']} | partitions={args.partitions} ===")

    t0 = time.perf_counter()
    df, steps = load_clean(spark, key)
    baskets = build_baskets(df).repartition(args.partitions).cache()
    N = baskets.count()
    t_prep = time.perf_counter() - t0
    min_count = min_count_from_support(min_sup, N)
    log(f"clean rows={steps[-1]['rows_after']}  transactions={N}  prep={t_prep:.1f}s")
    save_pdf(pd.DataFrame(steps), os.path.join(out, "cleaning_report.csv"))

    # ---- Spark SQL exploration ----------------------------------------
    exploded = baskets.select("TransactionID", F.explode("items").alias("item"))
    top = (exploded.groupBy("item").agg(F.count("*").alias("transactions"))
           .withColumn("support", F.col("transactions") / F.lit(N))
           .orderBy(F.desc("transactions"), "item"))
    save_pdf(to_pandas(top.limit(100)), os.path.join(out, "top_items.csv"))
    agg = [F.countDistinct("TransactionID").alias("transactions"), F.count("*").alias("item_lines")]
    if "Revenue" in df.columns:
        agg.append(F.round(F.sum("Revenue"), 2).alias("revenue"))
    monthly = df.groupBy(F.date_format("Date", "yyyy-MM").alias("month")).agg(*agg).orderBy("month")
    save_pdf(to_pandas(monthly), os.path.join(out, "monthly.csv"))

    # ---- the three algorithms on the same cached baskets ----------------
    tx_rdd = baskets.select("items").rdd.map(lambda r: tuple(r["items"])).cache()
    tx_rdd.count()
    algos = {
        "FP-Growth (MLlib)": lambda: run_fpgrowth(baskets, min_sup, min_conf)[1],
        "Apriori (RDD)": lambda: spark_apriori(sc, tx_rdd, min_count, log=None),
        "Eclat (RDD)": lambda: spark_eclat(sc, tx_rdd, min_count, args.partitions),
    }
    if args.skip_fpgrowth:
        algos.pop("FP-Growth (MLlib)")
    results, bench = {}, []
    for name, fn in algos.items():
        if args.skip_apriori and name.startswith("Apriori"):
            continue
        res, times = timed(fn, args.repeats)
        results[name] = res
        for r, t in enumerate(times, 1):
            bench.append({"algorithm": name, "run": r, "seconds": t, "itemsets": len(res),
                          "partitions": args.partitions})
        log(f"  {name:18s} median {statistics.median(times):.2f}s  itemsets={len(res)}")
    save_pdf(pd.DataFrame(bench), os.path.join(out, "spark_benchmark.csv"))
    ref = next(iter(results.values()))
    identical = all(r == ref for r in results.values())
    log(f"  outputs identical across algorithms: {identical}")

    # ---- association rules -------------------------------------------------
    if not args.skip_fpgrowth:
        model, _ = run_fpgrowth(baskets, min_sup, min_conf)
        rules = model.associationRules
        if "support" not in rules.columns:  # very old Spark: derive it
            fi = model.freqItemsets.withColumnRenamed("items", "all_items")
            rules = (rules.withColumn("all_items", F.array_sort(F.array_union("antecedent", "consequent")))
                     .join(fi.withColumn("all_items", F.array_sort("all_items")), "all_items")
                     .withColumn("support", F.col("freq") / F.lit(N)).drop("freq", "all_items"))
        rules = rules.filter(F.col("lift") >= cfg["min_lift"])
        rules_pdf = (
            to_pandas(rules.select(
                F.array_join(F.array_sort("antecedent"), " | ").alias("antecedent"),
                F.array_join("consequent", " | ").alias("consequent"),
                "support", "confidence", "lift",
            )).sort_values(["lift", "confidence", "antecedent"], ascending=[False, False, True])
        )
    else:
        # MLlib skipped: derive the same single-consequent rules from the
        # (identical) itemsets the distributed Eclat/Apriori produced
        from mba.rules import generate_rules

        rules_pdf = generate_rules(ref, N, min_conf, cfg["min_lift"])[
            ["antecedent", "consequent", "support", "confidence", "lift"]]
    save_pdf(rules_pdf, os.path.join(out, "association_rules.csv"))
    fi_pdf = pd.DataFrame(
        [{"itemset": " | ".join(sorted(s)), "length": len(s), "count": c, "support": c / N}
         for s, c in ref.items()]
    ).sort_values(["support", "itemset"], ascending=[False, True])
    save_pdf(fi_pdf, os.path.join(out, "frequent_itemsets.csv"))
    log(f"  rules={len(rules_pdf)}")

    # ---- scalability: partitions --------------------------------------------
    part_rows = []
    for p in args.partitions_list:
        b = baskets.repartition(p).cache()
        b.count()
        r = b.select("items").rdd.map(lambda x: tuple(x["items"])).cache()
        r.count()
        exp = {"Eclat (RDD)": lambda: spark_eclat(sc, r, min_count, p)}
        if not args.skip_fpgrowth:
            exp = {"FP-Growth (MLlib)": lambda: run_fpgrowth(b, min_sup, min_conf)[1], **exp}
        for name, fn in exp.items():
            _, times = timed(fn, args.repeats)
            part_rows.append({"partitions": p, "algorithm": name, "seconds": statistics.median(times)})
        b.unpersist()
        r.unpersist()
        log(f"  partitions={p}: " + ", ".join(f"{x['algorithm']}={x['seconds']:.2f}s" for x in part_rows[-len(exp):]))
    if part_rows:
        save_pdf(pd.DataFrame(part_rows), os.path.join(out, "spark_partitions.csv"))

    # ---- scalability: data volume (baskets replicated k times) -------------
    vol_rows = []
    for k in args.scale_factors:
        big = baskets.select("items")
        if k > 1:
            big = big.crossJoin(spark.range(k).withColumnRenamed("id", "copy")).select("items")
        big = big.repartition(args.partitions).cache()
        n_big = big.count()
        if args.skip_fpgrowth:
            big_rdd = big.rdd.map(lambda x: tuple(x["items"])).cache()
            mc_big = min_count_from_support(min_sup, n_big)
            vol_algo = "Eclat (RDD)"
            _, times = timed(lambda: spark_eclat(sc, big_rdd, mc_big, args.partitions), args.repeats)
            big_rdd.unpersist()
        else:
            vol_algo = "FP-Growth (MLlib)"
            _, times = timed(lambda: run_fpgrowth(big, min_sup, min_conf)[1], args.repeats)
        vol_rows.append({"scale_factor": k, "transactions": n_big,
                         "algorithm": vol_algo, "seconds": statistics.median(times)})
        big.unpersist()
        log(f"  volume x{k} ({n_big} tx): {vol_algo} {vol_rows[-1]['seconds']:.2f}s")
    if vol_rows:
        save_pdf(pd.DataFrame(vol_rows), os.path.join(out, "spark_volume.csv"))

    med = pd.DataFrame(bench).groupby("algorithm")["seconds"].median().to_dict()
    metrics = {
        "dataset": cfg["title"],
        "spark_version": spark.version,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "master": sc.master,
        "default_parallelism": sc.defaultParallelism,
        "partitions": args.partitions,
        "repeats": args.repeats,
        "transactions": N,
        "clean_rows": steps[-1]["rows_after"],
        "min_support": min_sup,
        "min_support_count": min_count,
        "min_confidence": min_conf,
        "preprocessing_seconds": t_prep,
        "median_seconds": med,
        "itemsets": len(ref),
        "rules": len(rules_pdf),
        "outputs_identical": identical,
        "fpgrowth_skipped": bool(args.skip_fpgrowth),
        "cleaning": steps,
    }
    with open(os.path.join(out, "spark_metrics.json"), "w") as fh:
        json.dump(metrics, fh, indent=2)
    baskets.unpersist()
    df.unpersist()
    return metrics


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", choices=list(DATASETS) + ["all"], default="all")
    ap.add_argument("--master", default=os.environ.get("SPARK_MASTER", "local[*]"))
    ap.add_argument("--partitions", type=int, default=8)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--driver-memory", default="4g")
    ap.add_argument("--partitions-list", default="2,4,8",
                    help="comma list for the partition experiment ('' to skip)")
    ap.add_argument("--scale-factors", default="1,2,4",
                    help="comma list for the data-volume experiment ('' to skip)")
    ap.add_argument("--skip-apriori", action="store_true", help="skip the slow RDD Apriori")
    ap.add_argument("--skip-fpgrowth", action="store_true",
                    help="skip MLlib FP-Growth (it can overflow the JVM stack on very large baskets)")
    a = ap.parse_args()
    a.partitions_list = [int(x) for x in a.partitions_list.split(",") if x.strip()]
    a.scale_factors = [int(x) for x in a.scale_factors.split(",") if x.strip()]

    spark = make_session(a.master, a.partitions, a.driver_memory)
    log(f"Spark {spark.version} | master={spark.sparkContext.master}")
    keys = list(DATASETS) if a.dataset == "all" else [a.dataset]
    try:
        for k in keys:
            run_dataset(spark, k, a)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
