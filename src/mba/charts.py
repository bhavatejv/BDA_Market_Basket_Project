"""Static report figures (matplotlib). Colours: validated categorical palette,
fixed order; one colour per algorithm everywhere in the project."""
from __future__ import annotations

import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ALGO_COLORS = {"Apriori": "#257de0", "FP-Growth": "#f47230", "Eclat": "#00b894"}
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK2,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlecolor": INK,
        "axes.titlelocation": "left",
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "figure.dpi": 150,
        "savefig.bbox": "tight",
    }
)


def _save(fig, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def _short(s, n=38):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def top_items(df: pd.DataFrame, title: str, path: str, n=15):
    d = df.head(n).iloc[::-1]
    fig, ax = plt.subplots(figsize=(8, 5.2))
    ax.barh([_short(x) for x in d["item"]], d["support"] * 100, color=BLUE, height=0.62)
    for y, v in enumerate(d["support"] * 100):
        ax.text(v + 0.15, y, f"{v:.1f}%", va="center", fontsize=8, color=INK2)
    ax.set_xlabel("Support (% of transactions)")
    ax.grid(axis="y", visible=False)
    ax.set_title(title)
    return _save(fig, path)


def monthly(df: pd.DataFrame, value: str, ylabel: str, title: str, path: str):
    fig, ax = plt.subplots(figsize=(8, 3.6))
    x = df["month"].astype(str)
    ax.plot(x, df[value], color=BLUE, linewidth=2, marker="o", markersize=5)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    step = max(1, len(x) // 12)
    ax.set_xticks(range(0, len(x), step))
    ax.set_xticklabels(list(x)[::step], rotation=45, ha="right")
    ax.set_ylim(bottom=0)
    return _save(fig, path)


def basket_sizes(sizes: pd.Series, title: str, path: str, clip=60):
    s = sizes.clip(upper=clip)
    fig, ax = plt.subplots(figsize=(8, 3.4))
    counts = s.value_counts().sort_index()
    ax.bar(counts.index, counts.values, color=BLUE, width=0.8)
    ax.set_xlabel(f"Distinct items per transaction (≥{clip} grouped)")
    ax.set_ylabel("Transactions")
    ax.grid(axis="x", visible=False)
    ax.set_title(title)
    return _save(fig, path)


def benchmark_bars(bench: pd.DataFrame, title: str, path: str):
    d = bench.groupby("algorithm", sort=False)["seconds"].median()
    order = [a for a in ALGO_COLORS if a in d.index]
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    vals = [d[a] for a in order]
    ax.bar(order, vals, color=[ALGO_COLORS[a] for a in order], width=0.55)
    for i, v in enumerate(vals):
        ax.text(i, v, f"{v:.3f} s", ha="center", va="bottom", fontsize=9, color=INK)
    ax.set_ylabel("Median execution time (s)")
    ax.grid(axis="x", visible=False)
    ax.set_title(title)
    return _save(fig, path)


def _lines(df, x, y, title, xlabel, ylabel, path, invert_x=False, logy=False, xfmt=None):
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    for algo, col in ALGO_COLORS.items():
        d = df[df["algorithm"] == algo].sort_values(x)
        if d.empty:
            continue
        ax.plot(d[x], d[y], color=col, linewidth=2, marker="o", markersize=5, label=algo)
        last = d.iloc[0] if invert_x else d.iloc[-1]
        ax.annotate(algo, (last[x], last[y]), xytext=(6, 0), textcoords="offset points",
                    color=INK, fontsize=8, va="center")
    if invert_x:
        ax.invert_xaxis()
    if logy:
        from matplotlib.ticker import FuncFormatter, LogLocator

        ax.set_yscale("log")
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
    if xfmt:
        ax.xaxis.set_major_formatter(xfmt)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.legend(loc="upper left")
    ax.set_title(title)
    return _save(fig, path)


def support_sweep(df, title, path):
    from matplotlib.ticker import FuncFormatter

    return _lines(df, "min_support", "seconds", title, "Minimum support (lower = harder)",
                  "Median execution time (s, log scale)", path, invert_x=True, logy=True,
                  xfmt=FuncFormatter(lambda v, _: f"{v*100:g}%"))


def scaling(df, title, path):
    from matplotlib.ticker import FuncFormatter

    return _lines(df, "fraction", "seconds", title, "Share of transactions used",
                  "Median execution time (s)", path,
                  xfmt=FuncFormatter(lambda v, _: f"{v*100:.0f}%"))


def rules_scatter(rules: pd.DataFrame, title: str, path: str):
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    sc = ax.scatter(rules["support"] * 100, rules["confidence"] * 100, c=rules["lift"],
                    cmap="Blues", s=16, edgecolors="#ffffff", linewidths=0.4, vmin=0)
    cb = fig.colorbar(sc, ax=ax)
    cb.set_label("Lift", color=INK2)
    cb.outline.set_visible(False)
    ax.set_xlabel("Support (%)")
    ax.set_ylabel("Confidence (%)")
    ax.set_title(title)
    return _save(fig, path)


def top_rules(rules: pd.DataFrame, title: str, path: str, n=10):
    import textwrap

    d = rules.head(n).iloc[::-1]
    labels = [
        "\n".join(textwrap.wrap(f"{str(a).replace(' | ', ' + ')} → {c}", 52))
        for a, c in zip(d["antecedent"], d["consequent"])
    ]
    fig, ax = plt.subplots(figsize=(8.5, 0.62 * len(d) + 1.0))
    ax.barh(range(len(d)), d["lift"], color=BLUE, height=0.62)
    ax.set_yticks(range(len(d)))
    ax.set_yticklabels(labels, fontsize=7.5, linespacing=1.1)
    for y, (l, c) in enumerate(zip(d["lift"], d["confidence"])):
        ax.text(l, y, f"  lift {l:.1f} · conf {c*100:.0f}%", va="center", fontsize=8, color=INK2)
    ax.set_xlabel("Lift")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, d["lift"].max() * 1.4)
    ax.set_title(title)
    return _save(fig, path)


def recommender(df: pd.DataFrame, title: str, path: str):
    import numpy as np

    x = np.arange(len(df))
    w = 0.36
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.bar(x - w / 2 - 0.01, df["hit_rate_rules"] * 100, w, color=BLUE, label="Association rules")
    ax.bar(x + w / 2 + 0.01, df["hit_rate_popularity"] * 100, w, color=ORANGE, label="Popularity baseline")
    for i, (a, b) in enumerate(zip(df["hit_rate_rules"] * 100, df["hit_rate_popularity"] * 100)):
        ax.text(i - w / 2, a, f"{a:.1f}", ha="center", va="bottom", fontsize=8, color=INK)
        ax.text(i + w / 2, b, f"{b:.1f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels([f"Top-{k}" for k in df["k"]])
    ax.set_ylabel("Hit rate (%)")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left")
    ax.set_title(title)
    return _save(fig, path)


def layout_map(zones: pd.DataFrame, title: str, path: str, max_zones=8, max_items=8):
    """Fig-3-style store map: each zone is an aisle, products in shelf order."""
    z = zones.head(max_zones)
    ncols = 4 if len(z) > 4 else len(z)
    nrows = (len(z) + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(3.1 * ncols, 2.9 * nrows), squeeze=False)
    for ax in axes.flat:
        ax.axis("off")
    for ax, row in zip(axes.flat, z.itertuples()):
        ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes, facecolor="#f4f8fe",
                                   edgecolor="#b6d5f8", linewidth=1.2))
        ax.text(0.05, 0.93, f"Aisle {row.zone}", transform=ax.transAxes, fontsize=10,
                fontweight="bold", color=INK, va="top")
        ax.text(0.05, 0.84, f"{row.n_products} products · avg lift {row.mean_internal_lift:.1f}",
                transform=ax.transAxes, fontsize=7, color=INK2, va="top")
        items = list(row.shelf_order)[:max_items]
        for j, it in enumerate(items):
            ax.text(0.07, 0.74 - j * 0.085, f"{j+1}. {_short(it, 30)}", transform=ax.transAxes,
                    fontsize=7, color=INK, va="top", fontweight="bold" if j == 0 else "normal")
        if row.n_products > max_items:
            ax.text(0.07, 0.74 - max_items * 0.085, f"+{row.n_products - max_items} more",
                    transform=ax.transAxes, fontsize=7, color=INK2, va="top")
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, fontweight="bold", color=INK)
    return _save(fig, path)
