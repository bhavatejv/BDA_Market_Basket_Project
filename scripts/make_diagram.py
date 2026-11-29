"""Draws docs/figures/workflow.png - the big-data workflow (extends Fig. 1 of the paper)."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "figures", "workflow.png")

INK, INK2 = "#191919", "#555555"
FILL = {"data": "#e8f1fc", "spark": "#fdeee6", "mine": "#e0f6f0", "app": "#f2f2f2"}
EDGE = {"data": "#257de0", "spark": "#f47230", "mine": "#00b894", "app": "#888888"}

stages = [
    ("data", "1. Data collection", "UCI Online Retail .csv.gz\nGroceries .csv"),
    ("spark", "2. Ingestion", "spark.read.csv\n(explicit schema)"),
    ("spark", "3. Preprocessing", "DataFrame API: remove\ncancellations, invalid qty/price,\nnon-products, duplicates"),
    ("spark", "4. Basket building", "groupBy(TransactionID)\n.agg(collect_set(Item))\n→ cached, partitioned"),
    ("mine", "5. Frequent itemsets", "FP-Growth (MLlib)\nApriori (RDD)\nEclat (RDD)"),
    ("mine", "6. Compare & verify", "same input & thresholds\nidentical outputs?\nexecution time"),
    ("mine", "7. Association rules", "support · confidence\nlift · leverage · conviction"),
    ("app", "8. Applications", "recommender (Hit@k)\nstore / catalogue layout\nStreamlit dashboard"),
]

fig, ax = plt.subplots(figsize=(13, 5.2))
ax.set_xlim(0, 4)
ax.set_ylim(0, 2)
ax.axis("off")
w, h = 0.86, 0.72
pos = [(0.07 + i * 0.98, 1.12) for i in range(4)] + [(0.07 + (3 - i) * 0.98, 0.12) for i in range(4)]
for (kind, title, body), (x, y) in zip(stages, pos):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.04",
                                facecolor=FILL[kind], edgecolor=EDGE[kind], linewidth=1.6))
    ax.text(x + 0.04, y + h - 0.07, title, fontsize=10.5, fontweight="bold", color=INK, va="top")
    ax.text(x + 0.04, y + h - 0.22, body, fontsize=8.6, color=INK2, va="top", linespacing=1.35)
for i in range(len(pos) - 1):
    (x1, y1), (x2, y2) = pos[i], pos[i + 1]
    if y1 == y2:
        start = (x1 + w, y1 + h / 2) if x2 > x1 else (x1, y1 + h / 2)
        end = (x2, y2 + h / 2) if x2 > x1 else (x2 + w, y2 + h / 2)
    else:
        start, end = (x1 + w / 2, y1), (x2 + w / 2, y2 + h)
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=14, color="#666666", lw=1.4))
legend = [("data", "Raw data"), ("spark", "Apache Spark (DataFrame / SQL)"),
          ("mine", "Mining (MLlib + RDD)"), ("app", "Business applications")]
for i, (k, lab) in enumerate(legend):
    ax.add_patch(FancyBboxPatch((0.07 + i * 0.98, 1.92), 0.06, 0.05, boxstyle="square,pad=0",
                                facecolor=FILL[k], edgecolor=EDGE[k]))
    ax.text(0.16 + i * 0.98, 1.945, lab, fontsize=8.5, color=INK, va="center")
os.makedirs(os.path.dirname(OUT), exist_ok=True)
fig.savefig(OUT, dpi=170, bbox_inches="tight", facecolor="white")
print(OUT)
