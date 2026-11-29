"""
Local analysis engine - runs the complete market-basket workflow of the paper
on both real datasets and writes every result the dashboard, report and slides
use into results/<dataset>/.

    python run_analysis.py                 # both datasets
    python run_analysis.py --dataset groceries --repeats 3

Steps (paper Fig. 1 workflow):
  1. load + clean data, build baskets                (preprocessing)
  2. exploratory statistics (top items, monthly trend, basket sizes)
  3. Apriori vs FP-Growth vs Eclat on identical input (fair benchmark)
     + support sweep + data-size scaling + output-equality check
  4. frequent itemsets + association rules (support, confidence, lift, ...)
  5. store / catalogue layout optimisation             (paper Fig. 3)
  6. recommender with temporal train/test evaluation

The Spark implementation of the same workflow is spark_pipeline.py.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import statistics
import sys
import time
from collections import Counter
from itertools import combinations

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))

import pandas as pd  # noqa: E402

from mba import charts  # noqa: E402
from mba.algorithms import ALGORITHMS, min_count_from_support  # noqa: E402
from mba.layout import optimise_layout  # noqa: E402
from mba.preprocessing import DATASETS, build_baskets  # noqa: E402
from mba.recommender import evaluate  # noqa: E402
from mba.rules import generate_rules, itemsets_to_frame  # noqa: E402

SWEEPS = {
    "online_retail": [0.03, 0.025, 0.02, 0.015, 0.0125, 0.01, 0.0085],
    "groceries": [0.005, 0.004, 0.003, 0.002, 0.0015, 0.001, 0.0007, 0.0005],
}
FRACTIONS = [0.1, 0.25, 0.5, 0.75, 1.0]


def timed(fn, *args, repeats=3):
    times, out = [], None
    for _ in range(repeats):
        t = time.perf_counter()
        out = fn(*args)
        times.append(time.perf_counter() - t)
    return out, times


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(key: str, repeats: int):
    cfg = DATASETS[key]
    out = os.path.join(ROOT, "results", key)
    fig = os.path.join(out, "figures")
    os.makedirs(fig, exist_ok=True)
    log(f"=== {cfg['title']} ===")

    # 1. preprocessing --------------------------------------------------
    df, rep = cfg["loader"](os.path.join(ROOT, cfg["file"]))
    rep.frame().to_csv(os.path.join(out, "cleaning_report.csv"), index=False)
    baskets = build_baskets(df)
    tx = baskets["items"].tolist()
    N = len(tx)
    min_sup, min_conf, min_lift = cfg["min_support"], cfg["min_confidence"], cfg["min_lift"]
    min_count = min_count_from_support(min_sup, N)

    # 2. exploration ------------------------------------------------------
    item_tx = Counter(i for t in tx for i in t)
    top = pd.DataFrame(
        [{"item": i, "transactions": c, "support": c / N} for i, c in item_tx.most_common()]
    )
    if "Revenue" in df:
        rev = df.groupby("Item")["Revenue"].sum()
        units = df.groupby("Item")["Quantity"].sum()
        top["units"] = top["item"].map(units)
        top["revenue"] = top["item"].map(rev).round(2)
    top.to_csv(os.path.join(out, "top_items.csv"), index=False)

    m = df.assign(month=df["Date"].dt.to_period("M").astype(str))
    agg = {"transactions": ("TransactionID", "nunique"), "item_lines": ("Item", "size")}
    if "Revenue" in df:
        agg["revenue"] = ("Revenue", "sum")
    monthly = m.groupby("month").agg(**agg).reset_index()
    monthly.to_csv(os.path.join(out, "monthly.csv"), index=False)

    profile = {
        "dataset": cfg["title"],
        "raw_rows": int(rep.steps[0]["rows_before"]),
        "clean_rows": int(len(df)),
        "transactions": int(N),
        "unique_items": int(len(item_tx)),
        "avg_basket_size": float(baskets["size"].mean()),
        "median_basket_size": float(baskets["size"].median()),
        "max_basket_size": int(baskets["size"].max()),
        "single_item_baskets": int((baskets["size"] == 1).sum()),
        "date_from": str(baskets["Date"].min().date()),
        "date_to": str(baskets["Date"].max().date()),
        "min_support": min_sup,
        "min_support_count": min_count,
        "min_confidence": min_conf,
        "min_lift": min_lift,
    }
    if "Revenue" in df:
        profile["total_revenue"] = float(df["Revenue"].sum())
        profile["countries"] = int(df["Country"].nunique())
        profile["customers"] = int(df["CustomerID"].nunique())
    else:
        profile["customers"] = int(df["Member_number"].nunique())

    charts.top_items(top, f"Top 15 {cfg['item_label']}s by support — {cfg['title']}",
                     os.path.join(fig, "top_items.png"))
    if "revenue" in monthly:
        charts.monthly(monthly, "revenue", "Revenue (£)", "Monthly revenue — UCI Online Retail",
                       os.path.join(fig, "monthly.png"))
    else:
        charts.monthly(monthly, "transactions", "Shopping trips",
                       f"Monthly shopping trips — {cfg['title']}", os.path.join(fig, "monthly.png"))
    charts.basket_sizes(baskets["size"], f"Basket size distribution — {cfg['title']}",
                        os.path.join(fig, "basket_sizes.png"),
                        clip=60 if key == "online_retail" else 10)

    # 3. fair benchmark ----------------------------------------------------
    log(f"benchmark at min_support={min_sup} (count {min_count}), {repeats} repeats")
    outputs, bench_rows = {}, []
    for name, fn in ALGORITHMS.items():
        res, times = timed(fn, tx, min_count, repeats=repeats)
        outputs[name] = res
        for r, t in enumerate(times, 1):
            bench_rows.append({"algorithm": name, "run": r, "seconds": t, "itemsets": len(res)})
        log(f"  {name:9s} median {statistics.median(times):.3f}s  itemsets={len(res)}")
    bench = pd.DataFrame(bench_rows)
    bench.to_csv(os.path.join(out, "benchmark.csv"), index=False)
    identical = outputs["Apriori"] == outputs["FP-Growth"] == outputs["Eclat"]
    assert identical, "algorithms disagree!"
    charts.benchmark_bars(bench, f"Execution time at {min_sup*100:g}% support — {cfg['title']}",
                          os.path.join(fig, "benchmark.png"))

    log("support sweep")
    sweep_rows = []
    for s in SWEEPS[key]:
        mc = min_count_from_support(s, N)
        for name, fn in ALGORITHMS.items():
            res, times = timed(fn, tx, mc, repeats=repeats)
            sweep_rows.append({
                "min_support": s, "min_count": mc, "algorithm": name,
                "seconds": statistics.median(times), "itemsets": len(res),
                "max_length": max(map(len, res)) if res else 0,
            })
        log(f"  {s}: " + ", ".join(f"{r['algorithm']}={r['seconds']:.3f}s" for r in sweep_rows[-3:])
            + f"  itemsets={sweep_rows[-1]['itemsets']}")
    sweep = pd.DataFrame(sweep_rows)
    sweep.to_csv(os.path.join(out, "support_sweep.csv"), index=False)
    charts.support_sweep(sweep, f"Execution time vs minimum support — {cfg['title']}",
                         os.path.join(fig, "support_sweep.png"))

    log("scaling with data size")
    rng = random.Random(42)
    idx = list(range(N))
    rng.shuffle(idx)
    scale_rows = []
    for f in FRACTIONS:
        sub = [tx[i] for i in idx[: int(N * f)]]
        mc = min_count_from_support(min_sup, len(sub))
        for name, fn in ALGORITHMS.items():
            res, times = timed(fn, sub, mc, repeats=repeats)
            scale_rows.append({"fraction": f, "transactions": len(sub), "algorithm": name,
                               "seconds": statistics.median(times), "itemsets": len(res)})
    scale = pd.DataFrame(scale_rows)
    scale.to_csv(os.path.join(out, "scaling.csv"), index=False)
    charts.scaling(scale, f"Execution time vs data size — {cfg['title']}",
                   os.path.join(fig, "scaling.png"))

    # 4. itemsets + rules ----------------------------------------------------
    itemsets = outputs["FP-Growth"]
    fi = itemsets_to_frame(itemsets, N)
    fi.drop(columns=["items"]).to_csv(os.path.join(out, "frequent_itemsets.csv"), index=False)
    rules = generate_rules(itemsets, N, min_conf, min_lift)
    rules_out = rules.drop(columns=["antecedent_items"])
    rules_out.to_csv(os.path.join(out, "association_rules.csv"), index=False)
    charts.rules_scatter(rules, f"{len(rules)} association rules — {cfg['title']}",
                         os.path.join(fig, "rules_scatter.png"))
    charts.top_rules(rules, f"Top 10 rules by lift — {cfg['title']}",
                     os.path.join(fig, "top_rules.png"))
    charts.top_rules(rules.sort_values(["confidence", "lift"], ascending=False),
                     f"Top 10 rules by confidence — {cfg['title']}",
                     os.path.join(fig, "top_rules_confidence.png"))

    # 5. layout -----------------------------------------------------------------
    supports = {i: c / N for i, c in item_tx.items()}
    pair_counts = {s: c for s, c in itemsets.items() if len(s) == 2}
    zones, lmetrics, _ = optimise_layout(rules, supports, pair_counts)
    zones_out = zones.copy()
    zones_out["shelf_order"] = zones_out["shelf_order"].map(lambda l: " | ".join(l))
    zones_out.to_csv(os.path.join(out, "layout_zones.csv"), index=False)
    label = "Optimised store layout" if key == "groceries" else "Optimised catalogue / page layout"
    charts.layout_map(zones, f"{label} — {cfg['title']}", os.path.join(fig, "layout.png"))

    # 6. recommender evaluation (temporal split) --------------------------------
    cut = int(N * 0.8)
    train, test = tx[:cut], tx[cut:]
    mine = ALGORITHMS["Eclat"](train, min_count_from_support(min_sup, len(train)))
    tr_rules = generate_rules(mine, len(train), min_conf, min_lift)
    rec_df, rec_meta = evaluate(train, test, tr_rules)
    rec_meta.update({
        "train_transactions": len(train), "test_transactions": len(test),
        "train_period": f"{baskets['Date'].iloc[0].date()} to {baskets['Date'].iloc[cut-1].date()}",
        "test_period": f"{baskets['Date'].iloc[cut].date()} to {baskets['Date'].iloc[-1].date()}",
        "train_rules": len(tr_rules),
    })
    rec_df.to_csv(os.path.join(out, "recommender_eval.csv"), index=False)
    charts.recommender(rec_df, f"Recommendation hit rate on unseen data — {cfg['title']}",
                       os.path.join(fig, "recommender.png"))

    # summary -----------------------------------------------------------------
    med = bench.groupby("algorithm")["seconds"].median().to_dict()
    summary = {
        "profile": profile,
        "cleaning": rep.steps,
        "benchmark_median_seconds": med,
        "fastest_algorithm": min(med, key=med.get),
        "outputs_identical": bool(identical),
        "frequent_itemsets": len(fi),
        "itemsets_by_length": fi["length"].value_counts().sort_index().to_dict(),
        "rules": len(rules),
        "rules_lift_gt_1": int((rules["lift"] > 1).sum()),
        "max_lift": float(rules["lift"].max()) if len(rules) else None,
        "max_confidence": float(rules["confidence"].max()) if len(rules) else None,
        "median_confidence": float(rules["confidence"].median()) if len(rules) else None,
        "layout": lmetrics,
        "recommender": rec_meta,
        "recommender_hit_rates": rec_df.to_dict(orient="records"),
        "environment": {
            "engine": "local single-node Python (src/mba)",
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "repeats": repeats,
        },
    }
    summary["itemsets_by_length"] = {int(k): int(v) for k, v in summary["itemsets_by_length"].items()}
    with open(os.path.join(out, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=2, default=str)
    log(f"done: {len(fi)} itemsets, {len(rules)} rules, fastest={summary['fastest_algorithm']}")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=list(DATASETS) + ["all"], default="all")
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args()
    keys = list(DATASETS) if a.dataset == "all" else [a.dataset]
    for k in keys:
        run(k, a.repeats)


if __name__ == "__main__":
    main()
