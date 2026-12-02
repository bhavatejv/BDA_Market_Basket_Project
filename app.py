"""
Market Basket Intelligence - Streamlit dashboard.

    streamlit run app.py

Reads the results written by run_analysis.py (local engine) and, when present,
spark_pipeline.py (results/<dataset>/spark/). No mining happens in the
dashboard except the live recommender, which applies the stored rules.
"""
from __future__ import annotations

import json
import os
import sys

import pandas as pd
import streamlit as st

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
from mba.recommender import RuleRecommender  # noqa: E402

SEP = " | "
ALGO_COLORS = {"Apriori": "#257de0", "FP-Growth": "#f47230", "Eclat": "#00b894"}
DATASETS = {
    "UCI Online Retail (541,909 invoice lines)": "online_retail",
    "Groceries (38,765 purchase rows)": "groceries",
}

st.set_page_config(page_title="Market Basket Intelligence", page_icon="🛒", layout="wide")


# --------------------------------------------------------------------------
# data access
# --------------------------------------------------------------------------
def res_path(key, *parts):
    return os.path.join(ROOT, "results", key, *parts)


@st.cache_data
def load_csv(key, name, spark=False):
    p = res_path(key, "spark", name) if spark else res_path(key, name)
    return pd.read_csv(p) if os.path.exists(p) else None


@st.cache_data
def load_json(key, name, spark=False):
    p = res_path(key, "spark", name) if spark else res_path(key, name)
    if not os.path.exists(p):
        return None
    with open(p) as fh:
        return json.load(fh)


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def wide(df, index, columns, values, order=None):
    w = df.pivot_table(index=index, columns=columns, values=values, aggfunc="median")
    cols = [c for c in (order or w.columns) if c in w.columns]
    return w[cols]


# --------------------------------------------------------------------------
# sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.title("🛒 Market Basket Intelligence")
    st.caption("CSE557 Big Data Analytics · Dataset Analysis for Real-Time Scenarios")
    label = st.selectbox("Dataset", list(DATASETS))
    key = DATASETS[label]

summary = load_json(key, "summary.json")
if summary is None:
    st.error("No results found. Run `python run_analysis.py` first.")
    st.stop()
profile = summary["profile"]
spark_metrics = load_json(key, "spark_metrics.json", spark=True)

# --------------------------------------------------------------------------
# header + KPIs
# --------------------------------------------------------------------------
st.title(profile["dataset"])
st.caption(
    f"{profile['date_from']} → {profile['date_to']} · min support {pct(profile['min_support'], 2)} "
    f"({profile['min_support_count']} transactions) · min confidence {pct(profile['min_confidence'], 0)} "
    f"· lift ≥ {profile['min_lift']:g}"
)
c = st.columns(6)
c[0].metric("Raw rows", f"{profile['raw_rows']:,}")
c[1].metric("Transactions", f"{profile['transactions']:,}")
c[2].metric("Distinct items", f"{profile['unique_items']:,}")
c[3].metric("Frequent itemsets", f"{summary['frequent_itemsets']:,}")
c[4].metric("Association rules", f"{summary['rules']:,}")
c[5].metric("Max lift", f"{summary['max_lift']:.1f}")

tabs = st.tabs(["📊 Explore", "⚙️ Algorithms", "🔗 Rules", "🛍️ Recommend",
                "🗺️ Layout", "⚡ Spark", "📄 Paper comparison"])

# --------------------------------------------------------------------------
# Explore
# --------------------------------------------------------------------------
with tabs[0]:
    st.subheader("Data preparation")
    st.dataframe(pd.DataFrame(summary["cleaning"]), hide_index=True)
    left, right = st.columns(2)
    top = load_csv(key, "top_items.csv")
    with left:
        st.markdown("**Top 15 items by support**")
        # Streamlit sorts bar labels alphabetically, so prefix the rank (01., 02., ...)
        # to keep the bars in support order, most popular at the top
        t = top.head(15).reset_index(drop=True)
        t["item"] = [f"{i + 1:02d}. {name}" for i, name in enumerate(t["item"])]
        t = t.set_index("item")[["support"]] * 100
        st.bar_chart(t.rename(columns={"support": "support %"}), horizontal=True, color="#257de0")
    monthly = load_csv(key, "monthly.csv")
    with right:
        metric = "revenue" if "revenue" in monthly else "transactions"
        st.markdown(f"**Monthly {metric}**")
        st.line_chart(monthly.set_index("month")[[metric]], color="#257de0")
    st.markdown(
        f"Average basket: **{profile['avg_basket_size']:.1f}** distinct items "
        f"(median {profile['median_basket_size']:.0f}, max {profile['max_basket_size']})."
    )

# --------------------------------------------------------------------------
# Algorithms
# --------------------------------------------------------------------------
with tabs[1]:
    med = summary["benchmark_median_seconds"]
    fastest = summary["fastest_algorithm"]
    st.subheader("Apriori vs FP-Growth vs Eclat — same data, same thresholds")
    cols = st.columns(3)
    for col, algo in zip(cols, ALGO_COLORS):
        speed = med[algo] / med[fastest]
        col.metric(algo, f"{med[algo]:.3f} s",
                   "fastest" if algo == fastest else f"{speed:.1f}× slower than {fastest}",
                   delta_color="normal" if algo == fastest else "inverse")
    if summary["outputs_identical"]:
        st.success(f"All three algorithms returned the identical {summary['frequent_itemsets']:,} "
                   "frequent itemsets — the comparison is like-for-like.")
    sweep = load_csv(key, "support_sweep.csv")
    scale = load_csv(key, "scaling.csv")
    a, b = st.columns(2)
    with a:
        st.markdown("**Execution time (s) vs minimum support**")
        w = wide(sweep, "min_support", "algorithm", "seconds", list(ALGO_COLORS)).sort_index(ascending=False)
        w.index = [pct(i, 2) for i in w.index]
        st.line_chart(w, color=[ALGO_COLORS[c] for c in w.columns])
    with b:
        st.markdown("**Execution time (s) vs share of transactions**")
        w = wide(scale, "fraction", "algorithm", "seconds", list(ALGO_COLORS))
        w.index = [pct(i, 0) for i in w.index]
        st.line_chart(w, color=[ALGO_COLORS[c] for c in w.columns])
    with st.expander("Sweep table"):
        st.dataframe(sweep, hide_index=True)
    env = summary["environment"]
    st.caption(f"Local engine: Python {env['python']}, {env['cpu_count']} CPU(s), "
               f"median of {env['repeats']} runs.")

# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------
rules = load_csv(key, "association_rules.csv")
with tabs[2]:
    st.subheader("Association rules")
    f1, f2, f3, f4 = st.columns(4)
    min_c = f1.slider("Min confidence", 0.0, 1.0, float(profile["min_confidence"]), 0.05)
    min_l = f2.slider("Min lift", 1.0, float(max(2.0, rules["lift"].max())), 1.0, 0.5)
    min_s = f3.slider("Min support %", 0.0, float(rules["support"].max() * 100),
                      float(profile["min_support"] * 100), 0.05)
    q = f4.text_input("Search item", "")
    r = rules[(rules.confidence >= min_c) & (rules.lift >= min_l) & (rules.support * 100 >= min_s)]
    if q:
        m = r.antecedent.str.contains(q, case=False, regex=False) | r.consequent.str.contains(q, case=False, regex=False)
        r = r[m]
    st.caption(f"{len(r):,} of {len(rules):,} rules")
    show = r.assign(
        **{"If customer buys": r.antecedent.str.replace(SEP, " + ", regex=False),
           "Recommend": r.consequent,
           "Support": (r.support * 100).round(2), "Confidence": (r.confidence * 100).round(1),
           "Lift": r.lift.round(2)}
    )[["If customer buys", "Recommend", "Support", "Confidence", "Lift"]]
    st.dataframe(show, hide_index=True, height=420,
                 column_config={"Support": st.column_config.NumberColumn(format="%.2f%%"),
                                "Confidence": st.column_config.NumberColumn(format="%.1f%%")})
    st.markdown("**Support vs confidence (size = lift)**")
    st.scatter_chart(r.assign(support_pct=r.support * 100, confidence_pct=r.confidence * 100),
                     x="support_pct", y="confidence_pct", size="lift", color="#257de0")
    st.download_button("⬇️ Download filtered rules (CSV)", r.to_csv(index=False),
                       file_name=f"{key}_rules.csv", mime="text/csv")

# --------------------------------------------------------------------------
# Recommend
# --------------------------------------------------------------------------
with tabs[3]:
    st.subheader("Live “frequently bought together” recommender")
    top = load_csv(key, "top_items.csv")
    popularity = dict(zip(top["item"], top["support"]))
    rr = rules.assign(antecedent_items=rules.antecedent.str.split(SEP, regex=False))
    rec = RuleRecommender(rr, popularity)
    options = sorted(set(rules.consequent) | {i for a in rr.antecedent_items for i in a})
    default = [rules.iloc[0]["antecedent"].split(SEP)[0]] if len(rules) else []
    basket = st.multiselect("Items in the customer's basket", options, default=default)
    k = st.slider("Number of recommendations", 1, 10, 5)
    if basket:
        recs = rec.recommend(basket, k, with_scores=True)
        out = pd.DataFrame(recs, columns=["Recommended item", "Score", "Lift", "Why"])
        # popularity fallbacks have no lift (None) -> make the columns numeric first
        out["Score"] = (pd.to_numeric(out["Score"], errors="coerce") * 100).round(1)
        out["Lift"] = pd.to_numeric(out["Lift"], errors="coerce").round(2)
        out["Why"] = out["Why"].str.replace(SEP, " + ", regex=False)
        st.dataframe(out, hide_index=True,
                     column_config={"Score": st.column_config.NumberColumn(
                         "P(item | basket) %", format="%.1f%%")})
    ev = load_csv(key, "recommender_eval.csv")
    meta = summary["recommender"]
    st.markdown("**Offline evaluation on unseen (later) transactions**")
    st.caption(f"Rules mined on {meta['train_period']} ({meta['train_transactions']:,} tx), "
               f"tested on {meta['test_period']} ({meta['test_baskets_evaluated']:,} baskets, one item hidden).")
    e = ev.assign(k=ev.k.map(lambda x: f"Top-{x}")).set_index("k")
    e = e[["hit_rate_rules", "hit_rate_popularity"]].rename(
        columns={"hit_rate_rules": "Association rules", "hit_rate_popularity": "Popularity baseline"}) * 100
    st.bar_chart(e, stack=False, color=["#257de0", "#f47230"])

# --------------------------------------------------------------------------
# Layout
# --------------------------------------------------------------------------
with tabs[4]:
    lm = summary["layout"]
    st.subheader("Optimised store layout" if key == "groceries" else "Optimised catalogue / page layout")
    c = st.columns(4)
    c[0].metric("Products placed", lm["products_placed"])
    c[1].metric("Zones / aisles", lm["zones"])
    c[2].metric("Co-purchases kept in one zone", pct(lm["copurchase_within_zone_optimised"]),
                f"random layout: {pct(lm['copurchase_within_zone_random'])}", delta_color="off")
    c[3].metric("Improvement vs random", f"{lm['improvement_factor']:.1f}×")
    zones = load_csv(key, "layout_zones.csv")
    n = st.slider("Zones to show", 1, int(len(zones)), min(8, int(len(zones))))
    cols = st.columns(4)
    for i, z in enumerate(zones.head(n).itertuples()):
        with cols[i % 4]:
            with st.container(border=True):
                st.markdown(f"**Aisle {z.zone}** · {z.n_products} items · lift {z.mean_internal_lift:.1f}")
                for j, item in enumerate(z.shelf_order.split(SEP), 1):
                    st.write(f"{j}. {'**' + item + '**' if j == 1 else item}")

# --------------------------------------------------------------------------
# Spark
# --------------------------------------------------------------------------
with tabs[5]:
    st.subheader("Apache Spark run")
    if spark_metrics is None:
        st.info("No Spark results yet. Run `spark-submit spark_pipeline.py` "
                "(or `python spark_pipeline.py`) and reload this page.")
    else:
        sm = spark_metrics
        st.caption(f"Spark {sm['spark_version']} · master {sm['master']} · {sm['partitions']} partitions "
                   f"· {sm['platform']}")
        cols = st.columns(len(sm["median_seconds"]) + 1)
        cols[0].metric("Preprocessing", f"{sm['preprocessing_seconds']:.1f} s")
        for col, (algo, sec) in zip(cols[1:], sm["median_seconds"].items()):
            col.metric(algo, f"{sec:.2f} s")
        if sm["outputs_identical"]:
            st.success(f"Spark algorithms agree: {sm['itemsets']:,} itemsets, {sm['rules']:,} rules.")
        if sm["itemsets"] == summary["frequent_itemsets"]:
            st.success("Spark and local engine produced the same number of frequent itemsets.")
        p = load_csv(key, "spark_partitions.csv", spark=True)
        v = load_csv(key, "spark_volume.csv", spark=True)
        a, b = st.columns(2)
        if p is not None:
            a.markdown("**Execution time (s) vs partitions**")
            a.line_chart(wide(p, "partitions", "algorithm", "seconds"))
        if v is not None:
            b.markdown("**FP-Growth time (s) vs data volume**")
            b.line_chart(v.set_index("transactions")[["seconds"]], color="#f47230")

# --------------------------------------------------------------------------
# Paper comparison
# --------------------------------------------------------------------------
with tabs[6]:
    st.subheader("Recent research paper vs this project")
    st.caption("S. R. Karimah and E. D. Udayanti, \"Comparison of Apriori and FP-Growth Algorithms in "
               "Market Basket Analysis for Online Book Sales\", JAIC vol. 10, no. 1, Feb 2026.")
    other = load_json("groceries" if key == "online_retail" else "online_retail", "summary.json")
    g = summary if key == "groceries" else other
    u = summary if key == "online_retail" else other
    rows = [
        ("Data", "Online book sales: 74,090 transactions, 14,482 books (Jan–Jun 2025)",
         f"UCI Online Retail {u['profile']['raw_rows']:,} rows / {u['profile']['transactions']:,} invoices; "
         f"Groceries {g['profile']['raw_rows']:,} rows / {g['profile']['transactions']:,} trips"),
        ("Platform", "Single machine, not distributed",
         "Apache Spark (DataFrame, MLlib, RDD) + Python engine + Streamlit"),
        ("Algorithms", "Apriori, FP-Growth",
         "Apriori, FP-Growth, Eclat (local and distributed)"),
        ("Fairness check", "same rules from both algorithms reported",
         "identical itemsets verified for all three algorithms"),
        ("Fastest", "FP-Growth on large data (Apriori on small data)",
         f"{u['fastest_algorithm']} (UCI), {g['fastest_algorithm']} (Groceries)"),
        ("Rule strength", "max confidence 90.3%, lift 183.3",
         f"UCI max confidence {pct(u['max_confidence'])}, max lift {u['max_lift']:.1f}; "
         f"Groceries max confidence {pct(g['max_confidence'])}, max lift {g['max_lift']:.2f}"),
        ("Layout", "not covered",
         f"Louvain zones; co-purchases inside a zone {u['layout']['improvement_factor']:.1f}× (UCI) and "
         f"{g['layout']['improvement_factor']:.1f}× (Groceries) vs random"),
        ("Evaluation", "execution time and memory (Apriori 469.5 MB vs FP-Growth 2.19 MB)",
         "execution time, support sweep, scaling, temporal hold-out Hit@k vs popularity baseline"),
    ]
    st.dataframe(
        pd.DataFrame(rows, columns=["Aspect", "Karimah & Udayanti 2026", "This project"]),
        hide_index=True,
    )
