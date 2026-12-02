"""
Draws docs/figures/architecture.png: the layered system architecture of the
project (data sources -> Spark processing -> mining -> analytics -> storage ->
presentation).

    python scripts/make_architecture.py
"""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, Rectangle  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "figures", "architecture.png")

plt.rcParams["font.family"] = ["Times New Roman", "Liberation Serif", "DejaVu Serif"]

NAVY = "#1F3864"
LAYERS = [
    # (layer name, band colour, [(box title, box body), ...])
    ("Data sources", "#EAF1FB", [
        ("UCI Online Retail", "online_retail.csv.gz\n541,909 invoice lines"),
        ("Groceries", "groceries_dataset.csv\n38,765 purchase rows"),
    ]),
    ("Processing layer\n(Apache Spark)", "#FDEEE4", [
        ("Spark driver", "builds the plan,\nmakes Apriori candidates"),
        ("Ingestion and cleaning", "spark.read.csv + DataFrame\nfilters (executors)"),
        ("Basket building", "groupBy(TransactionID)\ncollect_set(Item), cached"),
    ]),
    ("Mining layer", "#E6F6F1", [
        ("Spark engine", "MLlib FP-Growth,\nRDD Apriori, RDD Eclat"),
        ("Local Python engine", "Apriori, FP-Growth, Eclat\n(src/mba/algorithms.py)"),
        ("Verification", "identical itemsets?\nmedian execution time"),
    ]),
    ("Analytics layer", "#F2F2F2", [
        ("Association rules", "support, confidence, lift,\nleverage, conviction"),
        ("Recommender", "rule scoring,\nHit@k on future bills"),
        ("Layout optimiser", "lift graph + Louvain\nzones, shelf order"),
    ]),
    ("Storage", "#EAF1FB", [
        ("Results files", "results/<dataset>/ CSV, JSON, PNG\n(no database server)"),
    ]),
    ("Presentation layer", "#FDEEE4", [
        ("Streamlit dashboard", "app.py, 7 tabs"),
        ("Report and slides", "generated from results"),
    ]),
]

W, H = 12.0, 10.2
fig, ax = plt.subplots(figsize=(W, H), dpi=200)
ax.set_xlim(0, W)
ax.set_ylim(0, H)
ax.axis("off")

label_w, x0, x1 = 2.0, 0.1, W - 0.1
band_h, gap = 1.42, 0.30
y = H - 0.1
centres = []
for name, colour, boxes in LAYERS:
    top = y
    bot = y - band_h
    ax.add_patch(Rectangle((x0, bot), x1 - x0, band_h, facecolor=colour, edgecolor="#9AA7B8", lw=1))
    ax.text(x0 + 0.12, (top + bot) / 2, name, ha="left", va="center", fontsize=13, fontweight="bold",
            color=NAVY)
    n = len(boxes)
    inner_x0 = x0 + label_w + 0.2
    inner_w = x1 - 0.2 - inner_x0
    bw = (inner_w - (n - 1) * 0.3) / n
    for i, (t, b) in enumerate(boxes):
        bx = inner_x0 + i * (bw + 0.3)
        by = bot + 0.15
        bh = band_h - 0.3
        ax.add_patch(Rectangle((bx, by), bw, bh, facecolor="white", edgecolor=NAVY, lw=1.3))
        ax.text(bx + bw / 2, by + bh - 0.25, t, ha="center", va="center", fontsize=12.5, fontweight="bold",
                color=NAVY)
        ax.text(bx + bw / 2, by + bh / 2 - 0.15, b, ha="center", va="center", fontsize=11.5, color="black",
                linespacing=1.25)
    centres.append((top, bot))
    y = bot - gap

mid_x = x0 + label_w + 0.2 + (x1 - 0.2 - (x0 + label_w + 0.2)) / 2
for (t1, b1), (t2, b2) in zip(centres, centres[1:]):
    ax.add_patch(FancyArrowPatch((mid_x, b1 + 0.02), (mid_x, t2 - 0.02), arrowstyle="-|>",
                                 mutation_scale=16, color=NAVY, lw=1.6))

os.makedirs(os.path.dirname(OUT), exist_ok=True)
fig.savefig(OUT, bbox_inches="tight", facecolor="white")
print(OUT)
