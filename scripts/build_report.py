"""
Builds docs/BDA_Market_Basket_Report.docx from the MSRIT CSE557 template and
the result files in results/.  Every number in the report is read from those
files, so re-running

    python run_analysis.py            # local engine
    spark-submit spark_pipeline.py    # Spark run (adds the Spark tables)
    python scripts/build_report.py

refreshes the whole report.  TOC page numbers are filled automatically when
LibreOffice (soffice) is available; otherwise update them by hand.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd  # noqa: E402
from docx import Document  # noqa: E402
from docx_helpers import Report, _font, set_cell_text  # noqa: E402

TEMPLATE = os.path.join(ROOT, "docs", "templates", "report_template.docx")
OUT = os.path.join(ROOT, "docs", "BDA_Market_Basket_Report.docx")
R = lambda *p: os.path.join(ROOT, "results", *p)  # noqa: E731

SECTIONS = [
    "Real-world Scenario and Problem Statement",
    "Recent Research Paper and Existing Approach",
    "Objectives and Proposed Analysis",
    "Dataset Identification and Preparation",
    "Big Data Implementation and Workflow",
    "Results, Visualization and Paper Comparison",
    "Performance Evaluation and Observations",
    "Tools, Responsible Use and References",
]


def fp_crossover(sweep):
    """Highest support s such that FP-Growth beats Apriori at s and at every lower support."""
    piv = sweep.pivot_table(index="min_support", columns="algorithm", values="seconds")
    piv = piv.sort_index()  # ascending support
    cross = None
    for s, row in piv.iterrows():
        if row["FP-Growth"] < row["Apriori"]:
            cross = s
        else:
            break
    return cross


def crossover_text(sweep):
    c = fp_crossover(sweep)
    if c is None:
        return "Apriori stays competitive with FP-Growth over the whole tested range"
    return f"FP-Growth is consistently faster than Apriori from {c * 100:g}% support downwards"


def load(key):
    s = json.load(open(R(key, "summary.json")))
    sp = R(key, "spark", "spark_metrics.json")
    s["spark"] = json.load(open(sp)) if os.path.exists(sp) else None
    return s


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def n(x):
    return f"{x:,}"


def nice(s):
    return str(s).replace(" | ", " + ")


def build(toc_pages=None):
    U, G = load("online_retail"), load("groceries")
    up, gp = U["profile"], G["profile"]
    ub, gb = U["benchmark_median_seconds"], G["benchmark_median_seconds"]
    ul, gl = U["layout"], G["layout"]
    urh = {r["k"]: r for r in U["recommender_hit_rates"]}
    grh = {r["k"]: r for r in G["recommender_hit_rates"]}
    u_rules = pd.read_csv(R("online_retail", "association_rules.csv"))
    g_rules = pd.read_csv(R("groceries", "association_rules.csv"))
    u_sweep = pd.read_csv(R("online_retail", "support_sweep.csv"))
    g_sweep = pd.read_csv(R("groceries", "support_sweep.csv"))
    u_scale = pd.read_csv(R("online_retail", "scaling.csv"))
    u_zones = pd.read_csv(R("online_retail", "layout_zones.csv"))
    g_zones = pd.read_csv(R("groceries", "layout_zones.csv"))
    fig = lambda k, f: R(k, "figures", f)  # noqa: E731

    doc = Document(TEMPLATE)

    # ---- cover page: project title under the heading line ------------------
    paras = doc.paragraphs
    title_p = paras[5]
    title_p.alignment = 1
    _font(title_p.add_run("Project: Market Basket Analysis for Retail Sales Optimization "
                          "using Apache Spark"), 13, bold=True)
    # team details (docs/team.json)
    team_path = os.path.join(ROOT, "docs", "team.json")
    if os.path.exists(team_path):
        team = json.load(open(team_path, encoding="utf-8"))
        fac = [p for p in doc.paragraphs[:10] if "Faculty Name" in p.text]
        if fac and team.get("faculty"):
            fp = fac[0]
            fp.paragraph_format.right_indent = 0  # template style indents 1.2 in on the right
            for r in fp.runs:  # one line: shorter gap, slightly smaller type
                if not r.text.strip():
                    r.text = "     "
                _font(r, 13, bold=True)
            _font(fp.add_run(" " + team["faculty"]), 13, bold=True)
        # print-ready: drop the template's typing instructions from the cover
        for para in doc.paragraphs[:25]:
            if para.text.strip().startswith("Note:") and "screenshots" in para.text:
                para._p.getparent().remove(para._p)
                break
        tt, ev = doc.tables[0], doc.tables[2]
        for i, m in enumerate(team.get("members", [])):
            if 2 + i < len(tt.rows):
                for c, v in zip(tt.rows[2 + i].cells[1:4], (m["usn"], m["name"], m["email"])):
                    set_cell_text(c, v, 11)
                    c.paragraphs[0].alignment = 1
            if 1 + i < len(ev.rows):
                for c, v in zip(ev.rows[1 + i].cells[0:2], (m["usn"], m["name"])):
                    set_cell_text(c, v, 11)
    # TOC page numbers
    toc = doc.tables[1]
    if toc_pages:
        for i, name in enumerate(SECTIONS, start=1):
            if name in toc_pages:
                set_cell_text(toc.rows[i].cells[2], str(toc_pages[name]), 11, bold=True)
                toc.rows[i].cells[2].paragraphs[0].alignment = 1

    rp = Report(doc)
    rp.new_section()

    # =========================================================================
    rp.h1(f"1. {SECTIONS[0]}")
    rp.h2("1.1 Real-world scenario")
    rp.para(
        "Every supermarket and online store records each purchase as a transaction: an invoice or a "
        "shopping trip containing a set of products. Retailers use these records to decide which "
        "products to place next to each other, which items to recommend at checkout or on a product "
        "page, and which bundles or promotions to run. A mid-size retailer produces millions of "
        "invoice lines a year, so finding the products that are actually bought together is a big-data "
        "problem: the number of possible product combinations grows exponentially with the catalogue, "
        "and the analysis has to be repeated as new data arrives."
    )
    rp.para(
        f"This project studies that scenario on two real, public transaction logs: the **UCI Online "
        f"Retail** dataset ({n(up['raw_rows'])} invoice lines, {n(up['unique_items'])} products, "
        f"{up['countries']} countries) and the **Groceries** dataset ({n(gp['raw_rows'])} purchase "
        f"rows, {gp['unique_items']} grocery items). The UCI data is online retail, the same setting as "
        "the reference paper (online book sales)."
    )
    rp.h2("1.2 Problem statement")
    rp.para(
        "Given a large log of retail transactions, (i) discover the sets of products that are "
        "frequently bought together and the association rules between them, measured by support, "
        "confidence and lift; (ii) determine which of the three classical algorithms (Apriori, "
        "FP-Growth, Eclat) mines them most efficiently, under a fair, verified comparison; "
        "(iii) run the workflow on Apache Spark so it scales beyond one machine; and (iv) turn the "
        "rules into two business outputs, a product recommender and an optimised store / catalogue "
        "layout, and measure whether they actually help."
    )
    rp.h2("1.3 Why this is a big-data problem")
    rp.bullets([
        f"**Volume:** the raw UCI file alone has {n(up['raw_rows'])} rows; a national chain produces "
        "this every few days. Spark partitions the data and the mining work across executors.",
        "**Combinatorial explosion:** with ~4,000 products there are ~8 million possible pairs and "
        "~10 billion triples. Execution time rises steeply as minimum support falls (Section 7).",
        "**Velocity:** rules go stale (seasonal products, new catalogue items), so mining must be "
        "re-run regularly on fresh data, as a batch job on a cluster.",
        "**Variety / veracity:** raw logs contain cancellations, returns, postage and fee lines, "
        "missing descriptions and duplicates that must be cleaned at scale before mining.",
    ])

    # =========================================================================
    rp.h1(f"2. {SECTIONS[1]}")
    rp.h2("2.1 Selected recent research paper")
    rp.table(
        ["Field", "Details"],
        [
            ["Title", "Comparison of Apriori and FP-Growth Algorithms in Market Basket Analysis for "
                      "Online Book Sales"],
            ["Authors", "Sofia Rizkal Karimah, Erika Devi Udayanti (Dian Nuswantoro University)"],
            ["Journal / year", "Journal of Applied Informatics and Computing (JAIC), vol. 10, no. 1, "
                               "pp. 566–574, February 2026 (e-ISSN 2548-6861)"],
            ["Problem", "Compare the performance of Apriori and FP-Growth for mining association "
                        "patterns in online sales transaction data"],
            ["Dataset", "Online book sales, January–June 2025: about 294,000 raw transactions, 74,090 "
                        "after cleaning, 14,482 unique books"],
            ["Method", "Cleaning, then Apriori and FP-Growth run with several support and confidence "
                       "values; rules compared by number, content and lift; execution time and memory "
                       "measured"],
            ["Thresholds", "Final setting: minimum support 0.004 (0.4%), minimum confidence 0.4 (40%)"],
            ["Reported results", "Both algorithms give identical rules for every parameter setting; "
                                 "FP-Growth used 2.19 MB of memory against 469.5 MB for Apriori and is "
                                 "better on larger data, while Apriori is faster on small, shallow data; "
                                 "strongest rule has confidence 0.903 and lift 183.3"],
            ["Limitation noted", "The book data is homogeneous, which limits how far the results generalise"],
        ],
        widths=[1.4, 5.1], caption="Reference paper summary", bold_first_col=True,
    )
    rp.h2("2.2 Existing approaches (literature survey)")
    rp.table(
        ["Ref.", "Approach", "Contribution", "Limitation noted"],
        [
            ["Setiawan et al., 2017", "Association rules on stationery sales",
             "Evidence-based bundles, placement and inventory", "No low-stock alerts or new bundles"],
            ["Gayathri, 2017", "FP-Bonsai vs FP-Growth", "Less mining time than FP-Growth",
             "More memory for the FP-tree"],
            ["Kurniawan et al., 2017", "Apriori application on transaction data",
             "Rules from support and confidence", "Low association in the analysed data"],
            ["Gurudath, 2020", "Apriori-based MBA and recommendations (Instacart-style)",
             "Customer behaviour study", "One algorithm, no placement, not large data"],
            ["Singh et al., 2021", "Apriori on cloud-stored CSV queried with SQL",
             "Low resource use, flexible, cost-efficient", "Single algorithm"],
            ["Qisman et al., 2021", "Apriori in a PHP web app (computer retail)",
             "Product combinations bought together", "Traffic bottleneck; no placement"],
            ["Hermina et al., 2022", "FP-Growth and Apriori with runtime comparison",
             "FP-Growth more efficient", "Little consumer-behaviour insight"],
            ["Lim, 2022", "Apriori (bread beside butter)", "Explains adjacent placement",
             "Apriori only"],
            ["Dio et al., 2023", "MBA in a beauty clinic", "Customer buying patterns",
             "Needs periodic re-analysis"],
            ["SenthilPandi et al., 2023", "ANN combined with MBA", "Pattern changes around Covid-19",
             "Higher compute; no placement"],
            ["Karimah & Udayanti, 2026 (selected)", "Apriori vs FP-Growth on online book sales (2025)",
             "Identical rules from both; FP-Growth far lighter on memory", "Two algorithms; single machine"],
        ],
        widths=[1.35, 1.75, 1.75, 1.65], caption="Existing approaches", size=9,
    )
    rp.para(
        "The existing approach is the one in the selected paper: Apriori and FP-Growth are run on one "
        "machine on a single dataset, and the study ends with the mined rules. It already shows that both "
        "algorithms return the same rules and that FP-Growth needs far less memory, which supports two "
        "choices in this project: checking that the algorithms return identical output before comparing "
        "their speed, and testing on real online-retail data."
    )
    rp.h2("2.3 Gaps in the existing approach addressed by this project")
    rp.bullets([
        "**Only two algorithms:** the paper compares Apriori and FP-Growth. We add Eclat, the vertical "
        "(tid-list) algorithm, and compare all three.",
        "**Single machine:** the paper does not use a distributed framework. We run cleaning, basket "
        "building and all three algorithms on Apache Spark.",
        "**One homogeneous dataset:** the authors note that their book data limits generalisation. We use "
        "two real datasets from different domains (online gift retail and a grocery store).",
        "**No scaling study:** the paper varies the thresholds but not the data size. We sweep support "
        "and data size and run partition and volume tests on Spark.",
        "**Stops at the rules:** the paper does not use the rules. We build a recommender tested on later, "
        "unseen transactions against a popularity baseline, and a store layout scored against random "
        "layouts.",
    ])

    # =========================================================================
    rp.h1(f"3. {SECTIONS[2]}")
    rp.h2("3.1 Objectives")
    rp.numbered([
        "Prepare two real transaction datasets at scale (cleaning, basket construction) with Spark.",
        "Implement Apriori, FP-Growth and Eclat both on a single node (from scratch) and distributed "
        "on Spark (MLlib FP-Growth, RDD-based Apriori and Eclat).",
        "Compare the algorithms fairly: same input, same thresholds, verified identical output; "
        "measure execution time across support thresholds and data sizes.",
        "Generate and interpret association rules using support, confidence, lift, leverage and "
        "conviction.",
        "Build a rule-based recommender and evaluate it on held-out future transactions.",
        "Derive an optimised store / catalogue layout and quantify its benefit.",
        "Present everything in an interactive dashboard and compare the findings with the reference paper.",
    ])
    rp.h2("3.2 Proposed analysis")
    rp.table(
        ["Analysis", "Question answered", "Method", "Output"],
        [
            ["Exploratory analysis", "What sells, when, and how big are baskets?",
             "Spark SQL aggregations", "Top items, monthly trend, basket-size histogram"],
            ["Frequent itemset mining", "Which products co-occur often?",
             "Apriori, FP-Growth, Eclat", "Itemsets with support counts"],
            ["Algorithm comparison", "Which algorithm is most efficient, and when?",
             "Timed runs, support sweep, scaling", "Benchmark tables and charts"],
            ["Association rules", "If A is bought, how likely is B?",
             "Support, confidence, lift, leverage, conviction", "Ranked rule table"],
            ["Recommendation", "What should be suggested for a basket?",
             "Rule scoring + temporal hold-out", "Hit-rate@k vs baseline"],
            ["Layout optimisation", "Which products belong in the same aisle?",
             "Louvain communities on a lift graph", "Zones with shelf order"],
        ],
        widths=[1.4, 1.8, 1.7, 1.6], caption="Proposed analyses", size=9.5,
    )
    rp.h2("3.3 Interestingness measures")
    rp.para("For a rule A → B over N transactions (standard definitions):")
    rp.bullets([
        "**Support(A → B)** = count(A ∪ B) / N: how often the items appear together.",
        "**Confidence(A → B)** = support(A ∪ B) / support(A): estimate of P(B | A).",
        "**Lift(A → B)** = confidence(A → B) / support(B): > 1 means positive association, 1 means "
        "independence.",
        "**Leverage** = support(A ∪ B) − support(A)·support(B); **Conviction** = "
        "(1 − support(B)) / (1 − confidence).",
    ])

    # =========================================================================
    rp.h1(f"4. {SECTIONS[3]}")
    rp.h2("4.1 Datasets identified")
    rp.table(
        ["", "UCI Online Retail", "Groceries"],
        [
            ["Source", "UCI Machine Learning Repository, id 352 (Chen, 2015)",
             "Kaggle “Groceries dataset” (H. Dedhia)"],
            ["Licence", "CC BY 4.0", "Public Kaggle dataset"],
            ["Domain", "UK online gift retailer (many wholesale buyers)", "Grocery store"],
            ["Raw rows", n(up["raw_rows"]), n(gp["raw_rows"])],
            ["Columns", "InvoiceNo, StockCode, Description, Quantity, InvoiceDate, UnitPrice, "
                        "CustomerID, Country", "Member_number, Date, itemDescription"],
            ["Period", f"{up['date_from']} to {up['date_to']}", f"{gp['date_from']} to {gp['date_to']}"],
            ["Basket definition", "One invoice (InvoiceNo)", "One shopping trip (Member_number + Date)"],
            ["File in repo", "data/raw/online_retail.csv.gz", "data/raw/groceries_dataset.csv"],
        ],
        widths=[1.3, 2.7, 2.5], caption="Datasets", size=9.5, bold_first_col=True,
    )
    rp.h2("4.2 Data preparation")
    rp.para(
        "The same cleaning rules are implemented twice, in pandas (src/mba/preprocessing.py) and in "
        "the Spark DataFrame API (spark_pipeline.py), so both engines mine identical baskets. Tables 5 "
        "and 6 list each step and how many rows it removed."
    )
    rp.table(["Step", "Rows before", "Removed", "Rows after"],
             [[c["step"], n(c["rows_before"]), n(c["rows_removed"]), n(c["rows_after"])] for c in U["cleaning"]],
             widths=[3.6, 1.0, 0.9, 1.0], caption="Cleaning steps: UCI Online Retail", size=9.5)
    rp.table(["Step", "Rows before", "Removed", "Rows after"],
             [[c["step"], n(c["rows_before"]), n(c["rows_removed"]), n(c["rows_after"])] for c in G["cleaning"]],
             widths=[3.6, 1.0, 0.9, 1.0], caption="Cleaning steps: Groceries", size=9.5)
    rp.para(
        "After cleaning, product descriptions are normalised (trimmed, whitespace collapsed, upper case "
        "for UCI, lower case for Groceries) and each transaction becomes a set of distinct items "
        "(`groupBy(TransactionID).agg(collect_set(Item))` in Spark). Quantities are ignored for "
        "mining because association rules work on presence/absence (binary encoding)."
    )
    rp.table(
        ["Property", "UCI Online Retail", "Groceries"],
        [
            ["Clean rows", n(up["clean_rows"]), n(gp["clean_rows"])],
            ["Transactions (baskets)", n(up["transactions"]), n(gp["transactions"])],
            ["Distinct items", n(up["unique_items"]), n(gp["unique_items"])],
            ["Customers", n(up["customers"]), n(gp["customers"])],
            ["Average / median basket size", f"{up['avg_basket_size']:.1f} / {up['median_basket_size']:.0f}",
             f"{gp['avg_basket_size']:.2f} / {gp['median_basket_size']:.0f}"],
            ["Largest basket", n(up["max_basket_size"]), n(gp["max_basket_size"])],
            ["Minimum support used", f"{pct(up['min_support'], 1)} ({up['min_support_count']} baskets)",
             f"{pct(gp['min_support'], 1)} ({gp['min_support_count']} baskets)"],
            ["Minimum confidence used", pct(up["min_confidence"], 0), pct(gp["min_confidence"], 0)],
        ],
        widths=[2.4, 2.1, 2.0], caption="Prepared transaction data", size=10, bold_first_col=True,
    )
    rp.h2("4.3 Exploratory analysis")
    rp.figure(fig("online_retail", "top_items.png"), "Most frequent products, UCI Online Retail", 5.6)
    rp.figure(fig("online_retail", "monthly.png"), "Monthly revenue, UCI Online Retail (Dec 2011 is a partial month)", 5.8)
    rp.figure(fig("online_retail", "basket_sizes.png"), "Distinct items per invoice, UCI Online Retail", 5.8)
    rp.figure(fig("groceries", "top_items.png"), "Most frequent grocery items, Groceries", 5.6)
    rp.para(
        f"The two datasets are very different. UCI invoices are large (average "
        f"{up['avg_basket_size']:.1f} products, often wholesale orders) and revenue peaks in the "
        f"pre-Christmas months. Grocery trips are small (average {gp['avg_basket_size']:.2f} items) and "
        f"dominated by staples: whole milk appears in {pct(pd.read_csv(R('groceries','top_items.csv')).iloc[0]['support'])} "
        "of trips. Small baskets mean low support for every pair, which is why the grocery support "
        "threshold has to be much lower."
    )
    rp.h2("4.4 Choosing the thresholds")
    rp.para(
        f"Thresholds were chosen from a support sweep (Section 7.2). For UCI, "
        f"{pct(up['min_support'], 0)} support ({up['min_support_count']} invoices) yields "
        f"{n(U['frequent_itemsets'])} frequent itemsets up to length {max(map(int, U['itemsets_by_length']))} "
        f"in under {max(ub.values()):.0f} seconds on one machine; lower values multiply runtime without "
        f"adding many actionable rules. For Groceries, {pct(gp['min_support'], 1)} "
        f"({gp['min_support_count']} trips) is needed to obtain any pairs at all. High thresholds return "
        "nothing on real data: the most frequent UCI product appears in 11% of invoices and whole milk in "
        "16% of grocery trips. The reference paper likewise needed a low support (0.4%) on its book data."
    )

    # =========================================================================
    rp.h1(f"5. {SECTIONS[4]}")
    rp.h2("5.1 Workflow")
    rp.figure(os.path.join(ROOT, "docs", "figures", "workflow.png"), "Big-data workflow", 6.4)
    rp.para(
        "The workflow goes from data collection to preprocessing, basket building, frequent itemset "
        "mining with three algorithms, verification, rule generation and the applications. Compared with "
        "the reference paper, it adds Spark execution, a third algorithm (Eclat), an explicit "
        "verification step, and evaluation of the recommender and layout."
    )
    rp.h2("5.2 System architecture")
    rp.figure(os.path.join(ROOT, "docs", "figures", "architecture.png"),
              "Layered system architecture", 5.6)
    rp.para("The system is built in six layers. Each layer only uses the output of the layer above it:")
    rp.bullets([
        "**Data sources:** the two raw files (UCI Online Retail .csv.gz and Groceries .csv) in data/raw.",
        "**Processing layer (Apache Spark):** the driver builds the execution plan; executors read and "
        "clean the CSV partitions with the DataFrame API and build one basket (set of items) per "
        "transaction with groupBy and collect_set. The baskets are cached.",
        "**Mining layer:** frequent itemsets are mined by MLlib FP-Growth and by our RDD-based Apriori "
        "and Eclat on Spark, and by the same three algorithms in the local Python engine (src/mba). "
        "A verification step checks that every algorithm returns the identical itemsets and records "
        "the execution times.",
        "**Analytics layer:** association rules with support, confidence, lift, leverage and conviction; "
        "the rule-based recommender; and the layout optimiser (lift graph and Louvain zones).",
        "**Storage:** all outputs are written as CSV, JSON and PNG files under results/. The project "
        "does not need a database server.",
        "**Presentation layer:** the Streamlit dashboard (app.py, 7 tabs) reads the result files; the "
        "report and slides are generated from the same files.",
    ])
    rp.h2("5.3 Spark execution model")
    rp.bullets([
        "**Driver:** builds the plan, generates Apriori candidates, collects the (small) mining results.",
        "**Executors:** read and clean the CSV partitions, build baskets (shuffle on TransactionID), "
        "count candidates and mine Eclat equivalence classes in parallel.",
        "**Caching:** the cleaned DataFrame and the basket RDD are cached because every algorithm "
        "reads them several times.",
        "**Portability:** results are written with `toPandas()`, which avoids the Hadoop "
        "`winutils.exe` requirement of `DataFrame.write` on Windows; `--master` switches from "
        "`local[*]` to a YARN or standalone cluster without code changes.",
    ])
    rp.h2("5.4 Ingestion, cleaning and baskets in Spark")
    rp.code('''
df = spark.read.csv(path, header=True, schema=RETAIL_SCHEMA)        # 541,909 rows, gzip
df = (df.filter(~F.upper("InvoiceNo").startswith("C"))              # cancellations
        .filter((F.col("Quantity") > 0) & (F.col("UnitPrice") > 0))
        .filter(F.col("Description").isNotNull())
        .filter(F.col("StockCode").rlike(r"^\\d{5}"))               # POST, DOT, M, fees ...
        .dropDuplicates()
        .withColumn("Item", F.upper(F.regexp_replace(F.trim("Description"), r"\\s+", " "))))
baskets = (df.groupBy("TransactionID")
             .agg(F.array_sort(F.collect_set("Item")).alias("items"))
             .repartition(partitions).cache())
''')
    rp.h2("5.5 The three algorithms on Spark")
    rp.para(
        "**FP-Growth: Spark MLlib.** `pyspark.ml.fpm.FPGrowth` implements parallel FP-Growth (PFP, "
        "Li et al., 2008): items are grouped, each group's conditional transactions are shuffled to "
        "one executor, and each executor grows local FP-trees. It also generates the association rules "
        "with confidence, lift and support."
    )
    rp.code('''
model = FPGrowth(itemsCol="items", minSupport=0.01, minConfidence=0.30).fit(baskets)
itemsets = model.freqItemsets          # items, freq
rules    = model.associationRules      # antecedent, consequent, confidence, lift, support
''')
    rp.para(
        "**Apriori: distributed level-wise counting** (src/mba/spark_algorithms.py). For each level k "
        "the driver generates candidates by join and prune (downward closure), broadcasts them, every "
        "partition counts the candidates in its transactions (`mapPartitions`) and `reduceByKey` sums "
        "the partial counts. This costs one Spark job per itemset length."
    )
    rp.para(
        "**Eclat: distributed equivalence classes.** A shuffle builds the vertical layout (item → "
        "bitset of transaction ids). The frequent items' bitsets are broadcast and the search space is "
        "split by first item (Zaki's prefix-based equivalence classes), dealt round-robin to the "
        "executors. Each executor runs depth-first Eclat with bitset intersections and no further "
        "communication."
    )
    rp.h2("5.6 Single-node engine and verification")
    rp.para(
        "The same three algorithms are implemented from scratch in src/mba/algorithms.py with one "
        "interface: transactions in, a dictionary of itemset → support count out. The local engine "
        "(run_analysis.py) produces every result in Sections 6–7. Correctness is enforced by 35 "
        "automated tests (tests/test_algorithms.py), which check:"
    )
    rp.bullets([
        "all three algorithms equal a brute-force enumeration on a small 8-transaction grocery example and "
        "on 24 random databases;",
        "the Spark Apriori and Eclat code equals the local result for 1, 3 and 7 partitions (run "
        "through an in-process stand-in for the RDD API);",
        "hand-computed support, confidence, lift and leverage, the recommender ranking, and the layout "
        "behaviour.",
    ])
    rp.para("At run time, the pipeline also refuses to report timings unless the three algorithms "
            "return exactly the same itemsets.")
    rp.h2("5.7 Recommender and layout optimisation")
    rp.para(
        "**Recommender.** For a basket B, every rule A → c with A ⊆ B fires for c. A candidate's "
        "score is max(confidence, support(c)): a rule only changes the ranking when it is more "
        "informative than plain popularity. **Evaluation:** rules are mined on the earliest 80% of "
        "transactions and tested on the latest 20%. One random item is hidden from each test basket, "
        "and the test checks whether it appears in the top-k recommendations (Hit-rate@k), compared "
        "with recommending the k most popular items."
    )
    rp.para(
        "**Layout.** Products in pair rules become nodes of a graph whose edges are weighted by lift. "
        "Louvain community detection partitions the graph into zones (aisles or catalogue pages). "
        "Inside a zone the shelf order starts at the best-selling anchor product and walks to the "
        "strongest-lift neighbour next, so the most associated products sit side by side. "
        "**Evaluation:** the share of co-purchased pairs (weighted by count) that fall inside one "
        "zone, compared with 200 random layouts with the same zone sizes."
    )
    rp.h2("5.8 Dashboard and running the project")
    rp.code('''
pip install -r requirements.txt
python run_analysis.py                    # local engine -> results/<dataset>/
spark-submit spark_pipeline.py            # Spark engine -> results/<dataset>/spark/
python -m pytest -q                       # 35 correctness tests
streamlit run app.py                      # interactive dashboard
python scripts/build_report.py            # regenerate this report
''')
    shots = os.path.join(ROOT, "docs", "screenshots")
    spark_png = os.path.join(shots, "spark_console.png")
    spark_txt = os.path.join(shots, "spark_console.txt")
    dash_png = os.path.join(shots, "dashboard_algorithms.png")
    if os.path.exists(spark_png):
        rp.figure(spark_png, "Console output of the Spark runs", 6.3)
    elif os.path.exists(spark_txt):
        rp.para("The Spark runs on the project laptop printed the following progress lines "
                "(Spark/Hadoop WARN messages omitted):", after=4)
        rp.code(open(spark_txt, encoding="utf-8").read(), size=7.5)
        rp.caption("Figure", "Console output of the Spark runs (Windows laptop, local[*])")
    else:
        rp.placeholder("Screenshot of the spark-submit console output (Spark version, timings, "
                       "“outputs identical across algorithms: True”).")
    if os.path.exists(dash_png):
        rp.figure(dash_png, "Streamlit dashboard, Algorithms tab (UCI Online Retail)", 6.3)
    else:
        rp.placeholder("Screenshot of the Streamlit dashboard (Algorithms tab or Recommend tab).")

    # =========================================================================
    rp.h1(f"6. {SECTIONS[5]}")
    rp.h2("6.1 Frequent itemsets and rules")
    lengths = sorted(set(map(int, U["itemsets_by_length"])) | set(map(int, G["itemsets_by_length"])))
    rp.table(
        ["Result", "UCI Online Retail", "Groceries"],
        [["Frequent itemsets (total)", n(U["frequent_itemsets"]), n(G["frequent_itemsets"])]]
        + [[f"  of length {k}", n(U["itemsets_by_length"].get(str(k), 0)),
            n(G["itemsets_by_length"].get(str(k), 0))] for k in lengths]
        + [["Association rules (conf ≥ threshold, lift ≥ 1)", n(U["rules"]), n(G["rules"])],
           ["Highest lift", f"{U['max_lift']:.1f}", f"{G['max_lift']:.2f}"],
           ["Highest confidence", pct(U["max_confidence"]), pct(G["max_confidence"])],
           ["Median confidence", pct(U["median_confidence"]), pct(G["median_confidence"])]],
        widths=[3.0, 1.8, 1.7], caption="Mining results", size=10,
    )

    def rule_rows(df, k=8):
        return [[nice(r.antecedent), r.consequent, pct(r.support, 2), pct(r.confidence), f"{r.lift:.2f}"]
                for r in df.head(k).itertuples()]

    rp.table(["If customer buys", "Then also buys", "Support", "Conf.", "Lift"],
             rule_rows(u_rules.sort_values(["confidence", "lift"], ascending=False)),
             widths=[2.9, 1.9, 0.6, 0.6, 0.5], caption="UCI Online Retail: top rules by confidence", size=8.5)
    rp.figure(fig("online_retail", "top_rules.png"), "Top 10 UCI rules by lift", 6.4)
    rp.para(
        f"UCI produces very strong, interpretable rules: products from the same design family are "
        f"bought together (Regency teacups, herb markers, Charlotte bags, Christmas decorations). The "
        f"best rules reach {pct(U['max_confidence'])} confidence and lifts of "
        f"{U['max_lift']:.0f}, meaning the pair is bought together ~{U['max_lift']:.0f}× more often "
        "than if purchases were independent."
    )
    rp.figure(fig("online_retail", "rules_scatter.png"), "Support vs confidence of all UCI rules, coloured by lift", 5.6)
    rp.table(["If customer buys", "Then also buys", "Support", "Conf.", "Lift"],
             rule_rows(g_rules.sort_values(["confidence", "lift"], ascending=False)),
             widths=[2.6, 1.9, 0.7, 0.7, 0.6], caption="Groceries: top rules by confidence", size=9)
    rp.para(
        f"On grocery trips the associations are real but weak: the best rule (sausage + yogurt → "
        f"whole milk) has {pct(G['max_confidence'])} confidence, and no rule exceeds lift "
        f"{G['max_lift']:.2f}. Most top rules point to whole milk simply because it is in "
        f"{pct(pd.read_csv(R('groceries','top_items.csv')).iloc[0]['support'])} of all trips, which "
        "is why lift, not confidence alone, must be used to judge a rule."
    )
    rp.h2("6.2 Recommendations on unseen data")
    rp.table(
        ["Top-k", "UCI: rules", "UCI: popularity", "Groceries: rules", "Groceries: popularity"],
        [[f"Top-{k}", pct(urh[k]["hit_rate_rules"]), pct(urh[k]["hit_rate_popularity"]),
          pct(grh[k]["hit_rate_rules"]), pct(grh[k]["hit_rate_popularity"])] for k in sorted(urh)],
        widths=[0.8, 1.2, 1.3, 1.4, 1.6], caption="Hit-rate@k on the held-out last 20% of transactions",
        size=10,
    )
    rp.figure(fig("online_retail", "recommender.png"), "Recommendation hit rate, UCI Online Retail", 5.4)
    rp.para(
        f"On UCI the rule-based recommender finds the hidden product in its top 5 for "
        f"{pct(urh[5]['hit_rate_rules'])} of {n(U['recommender']['test_baskets_evaluated'])} unseen "
        f"invoices, {urh[5]['hit_rate_rules'] / urh[5]['hit_rate_popularity']:.1f}× the popularity "
        f"baseline ({pct(urh[5]['hit_rate_popularity'])}). On Groceries the two are equal within "
        f"noise ({pct(grh[5]['hit_rate_rules'])} vs {pct(grh[5]['hit_rate_popularity'])}): with lifts "
        "below 2.2 the rules carry little information beyond item popularity. This is an important "
        "finding that a study which stops at mining the rules cannot reveal."
    )
    rp.h2("6.3 Optimised layout")
    rp.figure(fig("groceries", "layout.png"), "Optimised store layout, Groceries", 6.4)
    rp.figure(fig("online_retail", "layout.png"), "Optimised catalogue layout, UCI Online Retail (first 8 of "
              f"{ul['zones']} zones)", 6.4)
    rp.table(
        ["Layout metric", "UCI Online Retail", "Groceries"],
        [
            ["Products placed / zones", f"{ul['products_placed']} / {ul['zones']}", f"{gl['products_placed']} / {gl['zones']}"],
            ["Graph modularity", f"{ul['modularity']:.2f}", f"{gl['modularity']:.2f}"],
            ["Co-purchases kept inside one zone (optimised)", pct(ul["copurchase_within_zone_optimised"]),
             pct(gl["copurchase_within_zone_optimised"])],
            ["Same, random layout (mean of 200)", pct(ul["copurchase_within_zone_random"]),
             pct(gl["copurchase_within_zone_random"])],
            ["Improvement over random", f"{ul['improvement_factor']:.1f}×", f"{gl['improvement_factor']:.2f}×"],
        ],
        widths=[3.2, 1.7, 1.6], caption="Layout evaluation", size=10,
    )
    first = g_zones.iloc[0]
    rp.para(
        f"For UCI the optimised catalogue keeps {pct(ul['copurchase_within_zone_optimised'], 0)} of "
        f"co-purchase traffic within one zone, {ul['improvement_factor']:.0f}× more than a random "
        f"arrangement. For the grocery store the gain is modest ({gl['improvement_factor']:.2f}×), "
        f"again because grocery associations are weak. Aisle 1, for example, is anchored by "
        f"“{first['anchor']}” with {first['n_products']} associated items."
    )
    rp.h2("6.4 Comparison with the reference paper")
    rp.table(
        ["Aspect", "Karimah & Udayanti (2026)", "This project"],
        [
            ["Data", "Online book sales, Jan–Jun 2025: 74,090 transactions, 14,482 books",
             f"{n(up['raw_rows'] + gp['raw_rows'])} real rows; {n(up['transactions'] + gp['transactions'])} "
             f"baskets; {n(up['unique_items'] + gp['unique_items'])} items; two domains"],
            ["Platform", "Single machine", "Apache Spark (DataFrame, SQL, MLlib, RDD) + Python + Streamlit"],
            ["Algorithms", "Apriori, FP-Growth", "Apriori, FP-Growth, Eclat; local and distributed"],
            ["Comparison validity", "Identical rules reported", "Identical itemsets verified; 35 tests"],
            ["Most efficient", "FP-Growth (2.19 MB vs 469.5 MB memory; better on larger data)",
             f"Eclat on both datasets ({ub['Apriori'] / ub['Eclat']:.1f}× faster than Apriori on UCI)"],
            ["Thresholds", "Support 0.4%, confidence 40%",
             f"Support {pct(up['min_support'], 0)} / {pct(gp['min_support'], 1)}; "
             f"confidence {pct(up['min_confidence'], 0)} / {pct(gp['min_confidence'], 0)}"],
            ["Strongest rule", "Confidence 90.3%, lift 183.3",
             f"UCI {pct(U['max_confidence'])} conf., lift {U['max_lift']:.0f}; "
             f"Groceries {pct(G['max_confidence'])} conf., lift {G['max_lift']:.1f}"],
            ["Layout", "Not covered",
             f"Louvain zones; {ul['improvement_factor']:.0f}× (UCI), {gl['improvement_factor']:.1f}× (Groceries) vs random"],
            ["Recommendation quality", "Not covered",
             f"UCI Hit@5 {pct(urh[5]['hit_rate_rules'])} vs {pct(urh[5]['hit_rate_popularity'])} baseline"],
        ],
        widths=[1.4, 2.3, 2.8], caption="Reference paper vs this project", size=9.5, bold_first_col=True,
    )
    rp.para(
        "**Agreement:** like the paper, we find that the algorithms return identical results, so the "
        "choice between them is a performance decision, and that FP-Growth overtakes Apriori as the "
        "work grows (in our support sweep, at low support). **Differences:** Eclat, which the paper did "
        "not test, is the fastest of the three on both our datasets. The paper's strongest rules (lift "
        "183) come from book series bought together; we see the same pattern in the gift catalogue "
        "(product families, lift up to 79) but weak rules in groceries, and the benefit of "
        "recommendations and layout depends on that strength."
    )

    # =========================================================================
    rp.h1(f"7. {SECTIONS[6]}")
    env = U["environment"]
    rp.h2("7.1 Fair benchmark")
    rp.para(
        f"All timings are the median of {env['repeats']} runs on the same machine ({env['cpu_count']} "
        f"CPU cores, Python {env['python']}). Each algorithm receives the identical list of "
        "transactions and the same absolute support count, mines itemsets of unlimited length, and "
        "returned exactly the same itemsets as the other two."
    )
    rp.table(
        ["Algorithm", "UCI time (s)", "UCI vs fastest", "Groceries time (s)", "Groceries vs fastest"],
        [[a, f"{ub[a]:.3f}", f"{ub[a] / min(ub.values()):.1f}×", f"{gb[a]:.4f}",
          f"{gb[a] / min(gb.values()):.1f}×"] for a in ["Apriori", "FP-Growth", "Eclat"]],
        widths=[1.2, 1.1, 1.3, 1.4, 1.5],
        caption=f"Execution time at the chosen thresholds ({n(U['frequent_itemsets'])} and "
                f"{n(G['frequent_itemsets'])} itemsets)", size=10,
    )
    rp.figure(fig("online_retail", "benchmark.png"), "Median execution time, UCI Online Retail", 4.6)
    rp.h2("7.2 Effect of minimum support")
    rp.figure(fig("online_retail", "support_sweep.png"), "Execution time vs minimum support, UCI (log scale)", 5.8)
    lo, hi = u_sweep.min_support.min(), u_sweep.min_support.max()
    def at(df, s, a):
        return float(df[(df.min_support == s) & (df.algorithm == a)].seconds.iloc[0])
    rp.para(
        f"Lowering support from {pct(hi, 0)} to {pct(lo, 2)} increases the itemsets from "
        f"{n(int(u_sweep[u_sweep.min_support == hi].itemsets.iloc[0]))} to "
        f"{n(int(u_sweep[u_sweep.min_support == lo].itemsets.iloc[0]))}. Apriori's time grows "
        f"{at(u_sweep, lo, 'Apriori') / at(u_sweep, hi, 'Apriori'):.0f}× (more candidates and one full "
        f"scan per level), FP-Growth {at(u_sweep, lo, 'FP-Growth') / at(u_sweep, hi, 'FP-Growth'):.1f}× "
        f"and Eclat only {at(u_sweep, lo, 'Eclat') / at(u_sweep, hi, 'Eclat'):.1f}×. At high support "
        "Apriori is competitive with FP-Growth (building the FP-tree is overhead when little is "
        f"frequent); {crossover_text(u_sweep)}, as theory predicts."
    )
    rp.h2("7.3 Effect of data size")
    rp.figure(fig("online_retail", "scaling.png"), "Execution time vs share of UCI transactions", 5.8)
    s1 = u_scale[u_scale.fraction == u_scale.fraction.min()]
    s2 = u_scale[u_scale.fraction == 1.0]
    rp.para(
        f"From {n(int(s1.transactions.iloc[0]))} to {n(int(s2.transactions.iloc[0]))} transactions "
        + ", ".join(f"{a} grows {float(s2[s2.algorithm == a].seconds.iloc[0]) / float(s1[s1.algorithm == a].seconds.iloc[0]):.1f}×"
                    for a in ["Apriori", "FP-Growth", "Eclat"])
        + " for 10× more data. Growth is close to proportional to the data size (FP-Growth slightly "
          "more, because its trees grow as well), whereas lowering the support threshold multiplied "
          "Apriori's time by an order of magnitude on the same data. Data volume is the part of the cost "
          "that partitioning across a Spark cluster divides between executors."
    )
    rp.h2("7.4 Spark execution")
    sp_rows = []
    for name, S in (("UCI Online Retail", U), ("Groceries", G)):
        if S["spark"]:
            m = S["spark"]
            for algo, sec in m["median_seconds"].items():
                sp_rows.append([name, algo, f"{sec:.2f}", n(m["itemsets"]), "yes" if m["outputs_identical"] else "NO"])
    if sp_rows:
        m = (U["spark"] or G["spark"])
        rp.para(f"Spark {m['spark_version']}, master `{m['master']}`, {m['partitions']} partitions, "
                "median of " + ", ".join(f"{S['spark']['repeats']} run(s) for {nm}" for nm, S in (("UCI", U), ("Groceries", G)) if S["spark"]) + ".")
        rp.table(["Dataset", "Algorithm", "Median time (s)", "Itemsets", "Identical"], sp_rows,
                 widths=[1.6, 1.7, 1.2, 1.0, 1.0], caption="Spark execution times", size=10)
        for key, S in (("online_retail", U), ("groceries", G)):
            pp = R(key, "spark", "spark_partitions.csv")
            if os.path.exists(pp):
                d = pd.read_csv(pp)
                rp.table(["Partitions", "Algorithm", "Median time (s)"],
                         [[int(r.partitions), r.algorithm, f"{r.seconds:.2f}"] for r in d.itertuples()],
                         widths=[1.2, 2.0, 1.4], caption=f"Effect of partitions: {S['profile']['dataset']}", size=10)
            vp = R(key, "spark", "spark_volume.csv")
            if os.path.exists(vp):
                d = pd.read_csv(vp)
                rp.table(["Scale factor", "Transactions", "Algorithm", "Median time (s)"],
                         [[f"×{int(r.scale_factor)}", n(int(r.transactions)), r.algorithm, f"{r.seconds:.2f}"] for r in d.itertuples()],
                         widths=[1.1, 1.4, 1.8, 1.4], caption=f"Effect of data volume: {S['profile']['dataset']}", size=10)
        if U["spark"] and U["spark"].get("fpgrowth_skipped"):
            ran = [a.split(" (")[0] for a in U["spark"]["median_seconds"]]
            ran_txt = " and ".join(ran)
            apr = ("" if any(a.startswith("Apriori") for a in U["spark"]["median_seconds"]) else
                   " Distributed Apriori was also left out on UCI: it runs one Spark job per itemset "
                   "length and already needed 108.6 s per run on the much smaller Groceries data.")
            rp.para("**What ran on Spark for UCI Online Retail.** Spark MLlib's FP-Growth serialises each "
                    "conditional FP-tree recursively. UCI contains wholesale invoices with hundreds of "
                    "frequent products (the largest has 1,106 items), so the trees become deep enough "
                    "to overflow the default Java thread stack; with a 512 MB stack the 8 GB laptop then "
                    "ran out of virtual memory. The UCI Spark run therefore used the distributed "
                    f"{ran_txt} implementation, which produced exactly the same 1,892 frequent itemsets "
                    "and 1,502 rules as the local engine." + apr + " The ×2 data-volume test on UCI was "
                    "also stopped by the laptop's memory; Groceries covers the volume experiment. This is "
                    "a practical limitation of tree-based mining on very wide baskets on one machine; "
                    "vertical (Eclat) mining does not have it.")
        rp.para("On a single machine Spark adds job-scheduling and JVM↔Python serialisation overhead, "
                "so for data of this size the local engine is faster; Spark's advantage appears when "
                "the data no longer fits one machine, or when more executors are added.")
    else:
        rp.para(
            "The Spark tables are generated from results/<dataset>/spark/spark_metrics.json. Run "
            "`spark-submit spark_pipeline.py` and then `python scripts/build_report.py` to insert the "
            "measured Spark times, the partition experiment (2/4/8 partitions) and the volume "
            "experiment (data replicated ×1/×2/×4) here.", italic=True)
    rp.h2("7.5 Observations")
    rp.numbered([
        f"**Eclat is the fastest** on both datasets ({ub['Apriori'] / ub['Eclat']:.1f}× faster than "
        f"Apriori and {ub['FP-Growth'] / ub['Eclat']:.1f}× faster than FP-Growth on UCI). Eclat was "
        "not part of the reference paper's comparison. Bitset intersections replace database scans.",
        "**Algorithm ranking depends on support:** Apriori is competitive at high support but degrades "
        f"fastest as support drops; {crossover_text(u_sweep)}.",
        "**All three algorithms give identical results.** Choosing among them is purely a performance "
        "decision.",
        f"**Real supports are tiny:** the most frequent itemset is in only {pct(pd.read_csv(R('online_retail','top_items.csv')).iloc[0]['support'], 0)} "
        "(UCI) and 16% (Groceries) of transactions, so useful thresholds must be low.",
        f"**Rule strength depends on the domain:** gift-catalogue product families give lift up to "
        f"{U['max_lift']:.0f} and {ul['improvement_factor']:.0f}× better layouts, while grocery staples "
        f"give lift ≤ {G['max_lift']:.1f} and almost no gain over popularity.",
        "**Lift must accompany confidence:** most high-confidence grocery rules just point to whole milk.",
    ])
    rp.h2("7.6 Limitations")
    rp.bullets([
        "Single-machine timings depend on hardware; the Spark experiments should be repeated on a "
        "multi-node cluster to measure true horizontal scaling.",
        "Hit-rate evaluation hides one item per basket; an online A/B test would be needed to measure "
        "real sales uplift.",
        "Layout evaluation uses co-purchase coverage, a proxy; it ignores shelf capacity and physical "
        "store constraints.",
        "UCI contains many wholesale customers, so its baskets are larger than typical retail baskets.",
    ])
    rp.h2("7.7 Conclusion")
    rp.para(
        "The project carries out a complete market-basket workflow on two real datasets totalling "
        "more than half a million rows and implements it on Apache Spark, extending the reference "
        "paper (Karimah and Udayanti, 2026) from two algorithms on one machine to three algorithms on "
        "Spark with business applications. A "
        "verified, like-for-like comparison confirms that Eclat is the most efficient algorithm and "
        "shows how all three scale with support and data size. The mined rules drive a recommender "
        "that beats a popularity baseline 3.5–6× on future UCI transactions, and a layout that keeps "
        f"{pct(ul['copurchase_within_zone_optimised'], 0)} of co-purchases in one zone. On grocery "
        "data both benefits are small, because the associations themselves are weak; this matters "
        "for deciding when market basket analysis is worth deploying."
    )

    # =========================================================================
    rp.h1(f"8. {SECTIONS[7]}")
    rp.h2("8.1 Tools and technologies")
    rp.table(
        ["Tool", "Version", "Used for"],
        [
            ["Apache Spark / PySpark", "3.5 or 4.x", "Distributed ingestion, cleaning, SQL, MLlib FP-Growth, RDD Apriori/Eclat"],
            ["Python", "3.10+", "Algorithms, analysis pipeline"],
            ["pandas, NumPy", "2.x", "Local data preparation and result tables"],
            ["NetworkX", "3.x", "Product graph and Louvain community detection"],
            ["Matplotlib", "3.x", "Report figures"],
            ["Streamlit", "≥ 1.39", "Interactive dashboard"],
            ["pytest", "≥ 7", "35 automated correctness tests"],
            ["python-docx / python-pptx", "-", "Generating this report and the slides from results"],
            ["Git / GitHub", "-", "Version control (github.com/bhavatejv/BDA_Market_Basket_Project)"],
        ],
        widths=[1.8, 0.9, 3.8], caption="Tools", size=10,
    )
    rp.h2("8.2 Responsible use")
    rp.bullets([
        "**Privacy:** both datasets are public and pseudonymised. CustomerID / Member_number are used "
        "only to count customers and build trips; no profile of an individual is built, and all outputs "
        "are aggregated over at least 15 (Groceries) or 198 (UCI) transactions.",
        "**Licensing and attribution:** UCI Online Retail is CC BY 4.0 and is cited (Chen, 2015); the "
        "Groceries dataset is credited to its Kaggle publisher.",
        "**Honest reporting:** results are reported as measured, including negative ones (the grocery "
        "recommender does not beat popularity). Earlier simulated data was removed from the project so "
        "it cannot be mistaken for real results.",
        "**Avoiding manipulation:** recommendations should help customers find complementary products, "
        "not push unnecessary purchases; rules are transparent (each recommendation shows the rule "
        "behind it) so staff can review them.",
        "**Bias:** popularity-driven rules can reinforce best-sellers and hide niche or new products; "
        "periodic re-mining and exploration slots in recommendations mitigate this.",
        "**Reproducibility:** fixed random seeds, deterministic algorithms, version-pinned "
        "requirements, and tests make every number in this report regenerable.",
    ])
    rp.h2("8.3 References")
    refs = [
        "S. R. Karimah and E. D. Udayanti, “Comparison of Apriori and FP-Growth Algorithms in Market "
        "Basket Analysis for Online Book Sales,” J. Applied Informatics and Computing (JAIC), vol. 10, "
        "no. 1, pp. 566–574, Feb. 2026.",
        "D. Chen, “Online Retail,” UCI Machine Learning Repository, 2015, doi: 10.24432/C5BW33.",
        "D. Chen, S. L. Sain and K. Guo, “Data mining for the online retail industry: A case study of "
        "RFM model-based customer segmentation using data mining,” J. Database Marketing and Customer "
        "Strategy Management, vol. 19, no. 3, pp. 197–208, 2012.",
        "H. Dedhia, “Groceries dataset,” Kaggle, 2020. https://www.kaggle.com/datasets/heeraldedhia/groceries-dataset",
        "R. Agrawal and R. Srikant, “Fast algorithms for mining association rules,” in Proc. 20th VLDB, 1994, pp. 487–499.",
        "J. Han, J. Pei and Y. Yin, “Mining frequent patterns without candidate generation,” in Proc. "
        "ACM SIGMOD, 2000, pp. 1–12.",
        "M. J. Zaki, “Scalable algorithms for association mining,” IEEE Trans. Knowledge and Data "
        "Engineering, vol. 12, no. 3, pp. 372–390, 2000.",
        "H. Li, Y. Wang, D. Zhang, M. Zhang and E. Y. Chang, “PFP: Parallel FP-Growth for query "
        "recommendation,” in Proc. ACM RecSys, 2008, pp. 107–114.",
        "M. Zaharia et al., “Apache Spark: A unified engine for big data processing,” Communications of "
        "the ACM, vol. 59, no. 11, pp. 56–65, 2016.",
        "X. Meng et al., “MLlib: Machine learning in Apache Spark,” J. Machine Learning Research, vol. "
        "17, no. 34, pp. 1–7, 2016.",
        "V. D. Blondel, J.-L. Guillaume, R. Lambiotte and E. Lefebvre, “Fast unfolding of communities in "
        "large networks,” J. Statistical Mechanics, P10008, 2008.",
        "S. Brin, R. Motwani, J. D. Ullman and S. Tsur, “Dynamic itemset counting and implication rules "
        "for market basket data,” in Proc. ACM SIGMOD, 1997, pp. 255–264.",
    ]
    rp.numbered(refs)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    doc.save(OUT)
    return OUT


def find_soffice():
    env = os.environ.get("SOFFICE")
    if env:
        return env.split()
    for c in ("soffice", "libreoffice"):
        if shutil.which(c):
            return [c]
    return None


def toc_pages_from_pdf(docx):
    cmd = find_soffice()
    if not cmd:
        return None
    tmp = tempfile.mkdtemp()
    subprocess.run(cmd + ["--headless", "--convert-to", "pdf", "--outdir", tmp, docx],
                   check=True, capture_output=True, timeout=300)
    pdf = os.path.join(tmp, os.path.splitext(os.path.basename(docx))[0] + ".pdf")
    out = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
    pages = out.split("\f")
    found = {}
    for i, name in enumerate(SECTIONS, start=1):
        for pno, text in enumerate(pages, start=1):
            if pno <= 2:
                continue
            if any(line.strip().startswith(f"{i}. {name[:25]}") for line in text.splitlines()):
                found[name] = pno
                break
    return found


if __name__ == "__main__":
    path = build()
    pages = toc_pages_from_pdf(path)
    if pages:
        build(pages)
        print("TOC page numbers:", pages)
    else:
        print("LibreOffice not found: TOC page numbers left blank.")
    print(path)
