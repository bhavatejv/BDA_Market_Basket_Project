# Market Basket Analysis for Retail Sales Optimization — on Apache Spark

**CSE557 Big Data Analytics · Dataset Analysis for Real-Time Scenarios · M S Ramaiah Institute of Technology**

Faculty: Uzma Sulthana · Team: Bhavatej V (1MS24CS049), K S Dev Nanjappa (1MS24CS073)

Reference paper: S. R. Karimah and E. D. Udayanti, *Comparison of Apriori and FP-Growth Algorithms in
Market Basket Analysis for Online Book Sales*, Journal of Applied Informatics and Computing (JAIC),
vol. 10, no. 1, pp. 566–574, February 2026.

The reference paper compares two algorithms (Apriori and FP-Growth) on one machine, on one dataset of
online book sales from 2025, and stops at the mined rules. This project extends it: **three
algorithms** (Apriori, FP-Growth, Eclat), **two real datasets with 580,674 rows**, run on **Apache
Spark**, with a verified fair comparison, support and data-size sweeps, a hold-out evaluation of a
rule-based recommender and a measurable store-layout optimisation.

## Headline results (local engine, laptop run; see `results/*/summary.json`)

| | UCI Online Retail | Groceries |
|---|---|---|
| Raw rows → baskets | 541,909 → 19,773 invoices | 38,765 → 14,963 trips |
| Distinct items | 3,986 | 167 |
| Min support / confidence | 1% / 30% | 0.1% / 5% |
| Frequent itemsets / rules | 1,892 / 1,502 | 750 / 94 |
| Strongest rule | 95% confidence, lift 79 | 26% confidence, lift 2.2 |
| Apriori · FP-Growth · Eclat (s, median of 3) | 10.42 · 6.47 · **1.15** | 0.130 · 0.186 · **0.065** |
| Identical itemsets from all 3 algorithms | ✅ | ✅ |
| Recommender Hit@5 vs popularity baseline | **9.7% vs 2.4% (4.1×)** | 25.9% vs 25.7% (≈1×) |
| Co-purchases kept inside one layout zone | **69% vs 4.7% random (15×)** | 16% vs 13% random (1.2×) |

**Main findings:** all three algorithms return identical itemsets (as the reference paper found for
Apriori and FP-Growth), so the choice is purely about speed. Eclat, which the paper did not test, is
the fastest on both datasets. Apriori degrades fastest as support falls. Rules from the gift catalogue
are strong and useful; grocery-trip rules are weak and add almost nothing over popularity.

## Project structure

```
├── run_analysis.py          # local engine: full workflow on both datasets -> results/
├── spark_pipeline.py        # Apache Spark engine: same workflow -> results/<dataset>/spark/
├── app.py                   # Streamlit dashboard
├── src/mba/
│   ├── preprocessing.py     # cleaning + basket construction (pandas), dataset config
│   ├── algorithms.py        # Apriori, FP-Growth, Eclat from scratch (same interface)
│   ├── spark_algorithms.py  # distributed Apriori and Eclat on Spark RDDs
│   ├── rules.py             # support, confidence, lift, leverage, conviction
│   ├── recommender.py       # rule-based recommender + temporal hold-out evaluation
│   ├── layout.py            # Louvain store/catalogue layout + evaluation vs random
│   └── charts.py            # report figures
├── tests/                   # 35 tests (brute-force checks, Spark logic, metrics)
├── data/raw/                # online_retail.csv.gz, groceries_dataset.csv (real data)
├── results/                 # generated CSV / JSON / PNG
├── scripts/                 # build_report.py, build_student_ppt.py, make_architecture.py, make_diagram.py
└── docs/                    # report (.docx), presentation (.pptx), templates, figures
```

## How to run

Requirements: Python 3.10+, Java 17 (or 11) for Spark.

```bash
pip install -r requirements.txt

python -m pytest -q                 # 35 correctness tests (~5 s)
python run_analysis.py              # local engine, both datasets (~3 min)
spark-submit spark_pipeline.py      # Spark engine (or: python spark_pipeline.py)
streamlit run app.py                # dashboard at http://localhost:8501

python scripts/build_report.py      # regenerate docs/BDA_Market_Basket_Report.docx
python scripts/build_student_ppt.py # regenerate docs/BDA_Market_Basket_Presentation.pptx
python scripts/make_architecture.py # regenerate docs/figures/architecture.png
```

Useful Spark options:

```bash
spark-submit spark_pipeline.py --dataset online_retail --partitions 8 --repeats 3
spark-submit spark_pipeline.py --partitions-list 2,4,8 --scale-factors 1,2,4,8
spark-submit spark_pipeline.py --master yarn            # on a cluster
spark-submit spark_pipeline.py --skip-apriori           # skip the slowest algorithm
```

On Windows: set `JAVA_HOME` to a JDK 17 folder. The pipeline writes its results with `toPandas()`,
so it does **not** need `winutils.exe`.

After a Spark run, re-run the two `scripts/build_*.py` commands so the report and slides pick up
the new Spark timings.

## What runs where

| Step | Local engine (`run_analysis.py`) | Spark (`spark_pipeline.py`) |
|---|---|---|
| Ingestion + cleaning | pandas | DataFrame API (`filter`, `rlike`, `dropDuplicates`) |
| Baskets | `groupby` | `groupBy().agg(collect_set())` |
| Exploration | pandas | Spark SQL aggregations |
| FP-Growth | from scratch (FP-tree) | **MLlib `FPGrowth`** (parallel FP-Growth) |
| Apriori | from scratch | **RDD**: broadcast candidates, `mapPartitions` counting, `reduceByKey` |
| Eclat | from scratch (bitset tid-lists) | **RDD**: vertical layout via shuffle, equivalence classes per executor |
| Rules | `rules.py` | MLlib `associationRules` |
| Scalability | support sweep, data-size sweep | partitions 2/4/8, data volume ×1/×2/×4 |

## Datasets

* **UCI Online Retail**: D. Chen (2015), UCI Machine Learning Repository,
  [doi:10.24432/C5BW33](https://doi.org/10.24432/C5BW33), CC BY 4.0. The official `.xlsx` file
  converted to CSV and gzipped; all 541,909 rows.
* **Groceries dataset**: H. Dedhia, Kaggle,
  <https://www.kaggle.com/datasets/heeraldedhia/groceries-dataset>; 38,765 rows.

See `data/README.md` for the schema and cleaning rules. The earlier simulated dataset was removed so
that no simulated result can be confused with a real one.
