"""
Builds docs/BDA_Market_Basket_Presentation.pptx from the MSRIT CSE557 slide
template and the result files in results/ (re-run after spark_pipeline.py to
add the Spark timings).

    python scripts/build_slides.py
"""
from __future__ import annotations

import copy
import json
import os

import pandas as pd
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "docs", "templates", "ppt_template.pptx")
OUT = os.path.join(ROOT, "docs", "BDA_Market_Basket_Presentation.pptx")
R = lambda *p: os.path.join(ROOT, "results", *p)  # noqa: E731

PURPLE = RGBColor(0x5B, 0x23, 0x8A)
PURPLE_TINT = RGBColor(0xF3, 0xEE, 0xF8)
INK = RGBColor(0x19, 0x19, 0x19)
INK2 = RGBColor(0x55, 0x55, 0x55)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GRID = RGBColor(0xE6, 0xE6, 0xE6)
ALGO = {"Apriori": RGBColor(0x25, 0x7D, 0xE0), "FP-Growth": RGBColor(0xF4, 0x72, 0x30),
        "Eclat": RGBColor(0x00, 0xB8, 0x94)}
BLUE, ORANGE = ALGO["Apriori"], ALGO["FP-Growth"]
FONT = "Arial"

X0, X1 = 0.6, 12.73          # content area (inches)
Y0, Y1 = 2.1, 6.75


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def n(x):
    return f"{x:,}"


class Deck:
    def __init__(self):
        self.prs = Presentation(TEMPLATE)
        self.contents_slide = self.prs.slides[1]
        self.footer_xml = [copy.deepcopy(sh._element) for sh in self.contents_slide.shapes
                           if sh.is_placeholder and sh.placeholder_format.idx in (11, 12)]
        self.layout = self.prs.slide_layouts[5]  # Title Only (logo + footer bar from master)

    # -- slide scaffolding -------------------------------------------------
    def slide(self, title, notes=None):
        s = self.prs.slides.add_slide(self.layout)
        tf = s.shapes.title.text_frame
        tf.text = ""
        r = tf.paragraphs[0].add_run()
        r.text = title
        r.font.size = Pt(32)
        r.font.bold = True
        r.font.name = "Times New Roman"
        tf.vertical_anchor = MSO_ANCHOR.BOTTOM
        for el in self.footer_xml:
            s.shapes._spTree.append(copy.deepcopy(el))
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    # -- primitives ------------------------------------------------------------
    def text(self, s, x, y, w, h, paras, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP, bullets=False, space_after=6):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
            setattr(tf, m, Inches(0.04))
        if isinstance(paras, str):
            paras = [paras]
        for i, p in enumerate(paras):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            para.space_after = Pt(space_after)
            runs = p if isinstance(p, list) else [(p, {})]
            if bullets:
                self._bullet(para)
            for t, opt in runs:
                r = para.add_run()
                r.text = t
                r.font.name = FONT
                r.font.size = Pt(opt.get("size", size))
                r.font.bold = opt.get("bold", bold)
                r.font.color.rgb = opt.get("color", color)
        return tb

    @staticmethod
    def _bullet(para):
        from pptx.oxml.ns import qn
        from lxml import etree

        pPr = para._p.get_or_add_pPr()
        pPr.set("marL", str(Inches(0.25)))
        pPr.set("indent", str(-Inches(0.22)))
        for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
            for e in pPr.findall(qn(tag)):
                pPr.remove(e)
        bf = etree.SubElement(pPr, qn("a:buFont"))
        bf.set("typeface", "Arial")
        bc = etree.SubElement(pPr, qn("a:buChar"))
        bc.set("char", "•")

    def card(self, s, x, y, w, h, title, body, fill=PURPLE_TINT, title_color=PURPLE, size=14,
             title_size=17):
        box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        box.adjustments[0] = 0.06
        box.fill.solid()
        box.fill.fore_color.rgb = fill
        box.line.fill.background()
        box.shadow.inherit = False
        self.text(s, x + 0.18, y + 0.12, w - 0.36, 0.45, title, size=title_size, bold=True, color=title_color)
        if body:
            self.text(s, x + 0.18, y + 0.6, w - 0.36, h - 0.7, body, size=size, color=INK,
                      bullets=isinstance(body, list) and len(body) > 1, space_after=4)
        return box

    def stat(self, s, x, y, w, value, label, color=PURPLE, vsize=36):
        self.text(s, x, y, w, 0.7, value, size=vsize, bold=True, color=color)
        self.text(s, x, y + 0.72, w, 0.6, label, size=13, color=INK2)

    def image(self, s, path, x, y, w=None, h=None):
        kw = {}
        if w:
            kw["width"] = Inches(w)
        if h:
            kw["height"] = Inches(h)
        return s.shapes.add_picture(path, Inches(x), Inches(y), **kw)

    def image_fit(self, s, path, x, y, w, h):
        from PIL import Image

        iw, ih = Image.open(path).size
        scale = min(w / iw, h / ih)
        pw, ph = iw * scale, ih * scale
        return s.shapes.add_picture(path, Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2),
                                    Inches(pw), Inches(ph))

    def table(self, s, x, y, w, header, rows, col_w=None, size=12, row_h=0.36):
        shp = s.shapes.add_table(len(rows) + 1, len(header), Inches(x), Inches(y), Inches(w),
                                 Inches(row_h * (len(rows) + 1)))
        t = shp.table
        if col_w:
            for i, cw in enumerate(col_w):
                t.columns[i].width = Inches(cw)
        for r in range(len(rows) + 1):
            t.rows[r].height = Inches(row_h)
            for c in range(len(header)):
                cell = t.cell(r, c)
                val = header[c] if r == 0 else rows[r - 1][c]
                cell.text = ""
                cell.margin_left = cell.margin_right = Inches(0.08)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = cell.text_frame.paragraphs[0]
                run = p.add_run()
                run.text = str(val)
                run.font.name = FONT
                run.font.size = Pt(size)
                run.font.bold = r == 0
                run.font.color.rgb = WHITE if r == 0 else INK
                cell.fill.solid()
                cell.fill.fore_color.rgb = PURPLE if r == 0 else (PURPLE_TINT if r % 2 == 0 else WHITE)
        return t

    def bar_chart(self, s, x, y, w, h, categories, series, colors, title=None, number_format='0.00',
                  legend=False, label_fmt=None, font_size=12):
        cd = CategoryChartData()
        cd.categories = categories
        for name, vals in series:
            cd.add_series(name, vals)
        gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
        ch = gf.chart
        self._style_chart(ch, title, legend, font_size)
        plot = ch.plots[0]
        plot.gap_width = 60
        plot.overlap = -10
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = label_fmt or number_format
        dl.number_format_is_linked = False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.font.size = Pt(font_size)
        dl.font.color.rgb = INK
        if len(series) == 1:
            for i, pt in enumerate(plot.series[0].points):
                pt.format.fill.solid()
                pt.format.fill.fore_color.rgb = colors[i]
        else:
            for ser, col in zip(plot.series, colors):
                ser.format.fill.solid()
                ser.format.fill.fore_color.rgb = col
        ch.value_axis.tick_labels.number_format = number_format
        ch.value_axis.tick_labels.number_format_is_linked = False
        return ch

    def line_chart(self, s, x, y, w, h, categories, series, colors, title=None, number_format="0.0"):
        cd = CategoryChartData()
        cd.categories = categories
        for name, vals in series:
            cd.add_series(name, vals)
        gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(x), Inches(y), Inches(w), Inches(h), cd)
        ch = gf.chart
        self._style_chart(ch, title, True, 12)
        for ser, col in zip(ch.plots[0].series, colors):
            ser.format.line.color.rgb = col
            ser.format.line.width = Pt(2.25)
            ser.smooth = False
            ser.marker.format.fill.solid()
            ser.marker.format.fill.fore_color.rgb = col
            ser.marker.format.line.color.rgb = col
            ser.marker.size = 7
        ch.value_axis.tick_labels.number_format = number_format
        ch.value_axis.tick_labels.number_format_is_linked = False
        return ch

    @staticmethod
    def _style_chart(ch, title, legend, font_size):
        ch.font.name = FONT
        ch.font.size = Pt(font_size)
        ch.font.color.rgb = INK2
        ch.has_title = bool(title)
        if title:
            ch.chart_title.text_frame.text = title
            tp = ch.chart_title.text_frame.paragraphs[0]
            tp.runs[0].font.size = Pt(14)
            tp.runs[0].font.bold = True
            tp.runs[0].font.color.rgb = INK
        ch.has_legend = legend
        if legend:
            ch.legend.position = XL_LEGEND_POSITION.TOP
            ch.legend.include_in_layout = False
            ch.legend.font.size = Pt(12)
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = GRID
        va.format.line.fill.background()
        ca = ch.category_axis
        ca.format.line.color.rgb = GRID
        ca.has_major_gridlines = False

    def save(self):
        self.prs.save(OUT)
        return OUT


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


def build():
    U, G = load("online_retail"), load("groceries")
    up, gp = U["profile"], G["profile"]
    ub, gb = U["benchmark_median_seconds"], G["benchmark_median_seconds"]
    ul, gl = U["layout"], G["layout"]
    urh = {r["k"]: r for r in U["recommender_hit_rates"]}
    grh = {r["k"]: r for r in G["recommender_hit_rates"]}
    u_rules = pd.read_csv(R("online_retail", "association_rules.csv"))
    g_rules = pd.read_csv(R("groceries", "association_rules.csv"))
    u_sweep = pd.read_csv(R("online_retail", "support_sweep.csv"))
    g_top = pd.read_csv(R("groceries", "top_items.csv"))
    u_top = pd.read_csv(R("online_retail", "top_items.csv"))
    fig = lambda k, f: R(k, "figures", f)  # noqa: E731
    d = Deck()

    # ---- 1 title ---------------------------------------------------------
    s1 = d.prs.slides[0]
    d.text(s1, 1.2, 2.75, 10.9, 1.6,
           [[("Market Basket Analysis for Retail Sales Optimization", {"size": 32, "bold": True, "color": PURPLE})],
            [("Apriori vs FP-Growth vs Eclat on Apache Spark — 580k real transaction rows",
              {"size": 18, "color": INK2})]],
           align=PP_ALIGN.CENTER)
    ph = s1.shapes[0]
    ph.top, ph.height = Inches(5.2), Inches(1.6)
    tf = ph.text_frame
    tf.clear()
    team_path = os.path.join(ROOT, "docs", "team.json")
    team = json.load(open(team_path, encoding="utf-8")) if os.path.exists(team_path) else {}
    members = "        ".join(f"{i}. {m['name']} ({m['usn']})" for i, m in enumerate(team.get("members", []), 1)) \
        or "1. Name, USN        2. Name, USN"
    lines = [("Presented by", 16, True), (members, 14, False)]
    if team.get("faculty"):
        lines.append((f"Faculty: {team['faculty']}", 13, False))
    lines.append(("Reference paper: Kumar et al., IEEE ICETITE 2024", 12, False))
    for i, (t, sz, b) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text, r.font.size, r.font.bold, r.font.name = t, Pt(sz), b, FONT
    if not team:
        s1.notes_slide.notes_text_frame.text = "Add docs/team.json (or edit this slide) with the team details."

    # ---- 2 contents: keep template text ----------------------------------

    # ---- 3 dataset intro --------------------------------------------------
    s = d.slide("Introduction of Dataset",
                "Two real, public datasets. UCI gives scale and strong product families; Groceries "
                "matches the paper's grocery-store setting.")
    for i, (P, name, src, basket, extra) in enumerate([
        (up, "UCI Online Retail", "UCI ML Repository #352 · CC BY 4.0", "basket = one invoice",
         f"{up['countries']} countries · {up['date_from'][:7]} → {up['date_to'][:7]}"),
        (gp, "Groceries", "Kaggle Groceries dataset", "basket = member + date (one trip)",
         f"{n(gp['customers'])} members · {gp['date_from'][:4]} → {gp['date_to'][:4]}"),
    ]):
        x = X0 + i * 6.15
        d.card(d.prs.slides[-1], x, Y0, 5.95, 4.55, name, None)
        d.text(s, x + 0.18, Y0 + 0.55, 5.6, 0.4, src, size=13, color=INK2)
        for j, (v, lab) in enumerate([(n(P["raw_rows"]), "raw rows"), (n(P["transactions"]), "transactions"),
                                      (n(P["unique_items"]), "distinct items")]):
            d.stat(s, x + 0.18 + j * 1.9, Y0 + 1.1, 1.85, v, lab, vsize=28)
        d.text(s, x + 0.18, Y0 + 2.6, 5.6, 1.8,
               [f"Avg. basket: {P['avg_basket_size']:.1f} items ({basket})", extra,
                "Most frequent: " + (u_top if i == 0 else g_top).iloc[0]["item"].lower()
                + f" ({pct((u_top if i == 0 else g_top).iloc[0]['support'], 0)} of baskets)"],
               size=14, bullets=True)

    # ---- 4 scenario & problem ------------------------------------------------
    s = d.slide("Real-world Scenario and Problem Statement",
                "Scenario: retailers must decide what to place together and what to recommend. "
                "Problem: do it at scale, fairly compare algorithms, and prove the outputs help.")
    d.card(s, X0, Y0, 5.9, 4.55, "Scenario",
           ["Every purchase is logged as a basket of products",
            "Retailers decide shelf placement, cross-sell and bundles from these logs",
            "Millions of lines per year → combinations explode (≈8M pairs for 4k products)",
            "Rules go stale → mining must be re-run on fresh data"], size=15)
    d.card(s, X0 + 6.2, Y0, 5.9, 4.55, "Problem statement",
           ["Find products bought together and rank rules by support, confidence and lift",
            "Pick the most efficient of Apriori, FP-Growth, Eclat — with a verified, fair comparison",
            "Run the pipeline on Apache Spark",
            "Turn rules into a recommender and a store layout, and measure the benefit"],
           fill=RGBColor(0xFD, 0xEE, 0xE6), title_color=RGBColor(0xB4, 0x4B, 0x12), size=15)

    # ---- 5 paper (table) ---------------------------------------------------
    s = d.slide("Recent Research Paper and Existing Approach",
                "Kumar et al. 2024 is the base paper. Rows summarise problem, data, method and results.")
    d.table(s, X0, Y0, 12.1, ["Aspect", "Kumar et al., “Market Basket Analysis for Retail Sales Optimization”, IEEE ICETITE 2024"], [
        ["DOI", "10.1109/IC-ETITE58242.2024.10493283"],
        ["Problem", "Recommend frequently bought grocery items; optimise product placement"],
        ["Data", "Grocery sample: 10 products, 30 transactions, Oct 2023"],
        ["Method", "Preprocess → Apriori, FP-Growth, Eclat → pick fastest → itemsets → layout; HTML/CSS website"],
        ["Thresholds", "Min support 70% (21 of 30), min confidence 90%"],
        ["Results", "Rules up to 100% confidence (Milk → Coffee); Eclat fastest; manual layout (Fig. 3)"],
        ["Gaps", "Toy data · no output-equality check · one threshold · no evaluation of recommendations or layout"],
    ], col_w=[1.6, 10.5], size=13, row_h=0.56)

    # ---- 6 existing approaches -------------------------------------------------
    s = d.slide("Existing Approaches (from the paper's survey)")
    d.table(s, X0, Y0, 12.1, ["Work", "Approach", "Limitation"], [
        ["Setiawan et al. 2017", "Association rules, stationery bundles", "No stock alerts / new bundles"],
        ["Gayathri 2017", "FP-Bonsai vs FP-Growth", "More memory for FP-tree"],
        ["Gurudath 2020", "Apriori-based recommendations", "One algorithm, no placement, small data"],
        ["Qisman et al. 2021", "Apriori in a PHP web app", "Backend bottleneck, no placement"],
        ["Hermina et al. 2022", "FP-Growth vs Apriori runtime", "Little behaviour insight"],
        ["SenthilPandi et al. 2023", "ANN + market basket analysis", "Compute-heavy, no placement"],
        ["Kumar et al. 2024", "3 algorithms + layout + website", "Toy data, unverified comparison"],
    ], col_w=[2.8, 4.9, 4.4], size=13, row_h=0.5)

    # ---- 7 objectives ------------------------------------------------------------
    s = d.slide("Objectives and Proposed Analysis")
    objs = ["Prepare 2 real datasets at scale with Spark",
            "Implement Apriori, FP-Growth, Eclat — local and distributed",
            "Fair comparison: identical output verified; support & size sweeps",
            "Rules with support, confidence, lift, leverage, conviction",
            "Recommender evaluated on future transactions",
            "Algorithmic store / catalogue layout, scored vs random",
            "Interactive Streamlit dashboard"]
    for i, o in enumerate(objs):
        y = Y0 + i * 0.64
        c = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(X0), Inches(y + 0.04), Inches(0.42), Inches(0.42))
        c.fill.solid()
        c.fill.fore_color.rgb = PURPLE
        c.line.fill.background()
        c.text_frame.text = str(i + 1)
        c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
        c.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
        c.text_frame.paragraphs[0].runs[0].font.bold = True
        c.text_frame.paragraphs[0].runs[0].font.color.rgb = WHITE
        d.text(s, X0 + 0.6, y + 0.02, 5.6, 0.5, o, size=15, anchor=MSO_ANCHOR.MIDDLE)
    d.table(s, 6.95, Y0, 5.78, ["Analysis", "Method"], [
        ["Exploration", "Spark SQL aggregates"],
        ["Frequent itemsets", "Apriori · FP-Growth · Eclat"],
        ["Algorithm comparison", "Timed runs, sweeps"],
        ["Association rules", "Support / conf. / lift"],
        ["Recommendation", "Temporal hold-out, Hit@k"],
        ["Layout", "Louvain on lift graph"],
    ], col_w=[2.5, 3.28], size=13, row_h=0.62)

    # ---- 8 preparation -------------------------------------------------------------
    s = d.slide("Dataset Identification and Preparation",
                "The same cleaning runs in pandas and in the Spark DataFrame API, so both engines see "
                "identical baskets.")
    rows = [[c["step"].replace(" (InvoiceNo starts with 'C')", "").replace(" (POST, DOT, M, BANK CHARGES, ...)", ""),
             n(c["rows_removed"]), n(c["rows_after"])] for c in U["cleaning"]]
    d.text(s, X0, Y0 - 0.05, 7, 0.4, "UCI Online Retail cleaning (Spark DataFrame API)", size=15, bold=True, color=PURPLE)
    d.table(s, X0, Y0 + 0.4, 7.2, ["Step", "Removed", "Rows left"], rows, col_w=[4.6, 1.2, 1.4], size=13, row_h=0.5)
    d.text(s, X0, Y0 + 4.0, 7.2, 0.7,
           f"Groceries: {n(G['cleaning'][-1]['rows_removed'])} duplicate rows removed → {n(gp['clean_rows'])} rows",
           size=14, color=INK2)
    d.card(s, 8.15, Y0, 4.58, 4.55, "Basket construction",
           ["groupBy(TransactionID) + collect_set(Item)",
            "Descriptions trimmed and case-normalised",
            "Presence/absence only (quantity ignored), as in the paper",
            f"UCI: {n(up['transactions'])} invoices, avg {up['avg_basket_size']:.0f} items",
            f"Groceries: {n(gp['transactions'])} trips, avg {gp['avg_basket_size']:.1f} items"], size=14)

    # ---- 9 EDA ----------------------------------------------------------------------
    s = d.slide("Exploratory Analysis")
    d.image_fit(s, fig("online_retail", "top_items.png"), X0 - 0.2, Y0 - 0.1, 6.5, 4.75)
    d.image_fit(s, fig("online_retail", "monthly.png"), 6.75, Y0 + 0.1, 5.95, 2.6)
    d.text(s, 6.85, Y0 + 2.9, 5.8, 1.7,
           ["Revenue peaks before Christmas (Sep–Nov 2011)",
            f"Top UCI product is in only {pct(u_top.iloc[0]['support'], 0)} of invoices; whole milk in "
            f"{pct(g_top.iloc[0]['support'], 0)} of grocery trips",
            "→ the paper's 70% support would find nothing on real data"], size=14, bullets=True)

    # ---- 10 workflow ---------------------------------------------------------------
    s = d.slide("Big Data Implementation and Workflow",
                "Extends the paper's Fig. 1 workflow with Spark execution, verification and evaluation.")
    d.image_fit(s, os.path.join(ROOT, "docs", "figures", "workflow.png"), X0, Y0, 12.1, 4.65)

    # ---- 11 spark implementation ------------------------------------------------------
    s = d.slide("Three Algorithms on Apache Spark")
    cards = [
        ("FP-Growth · Spark MLlib", ["pyspark.ml.fpm.FPGrowth", "Parallel FP-Growth (PFP): group-wise conditional trees per executor",
                                     "Also generates rules with confidence, lift, support"], RGBColor(0xFD, 0xEE, 0xE6)),
        ("Apriori · RDD", ["Driver: join + prune candidates, broadcast", "Executors: mapPartitions counting",
                           "reduceByKey sums counts · one job per level"], RGBColor(0xE8, 0xF1, 0xFC)),
        ("Eclat · RDD", ["Shuffle builds item → tid bitset", "Classes split by first item across executors",
                         "Depth-first bitset intersections, no further shuffles"], RGBColor(0xE0, 0xF6, 0xF0)),
    ]
    for i, (t, b, f) in enumerate(cards):
        d.card(s, X0 + i * 4.1, Y0, 3.9, 2.85, t, b, fill=f, title_color=INK, size=13, title_size=16)
    d.text(s, X0, Y0 + 3.05, 12.1, 1.6,
           [[("Verified: ", {"bold": True, "color": PURPLE}),
             ("35 automated tests — all three algorithms equal brute force on the paper's Table 1 and 24 "
              "random databases; Spark Apriori/Eclat equal the local result on 1, 3 and 7 partitions.", {})],
            [("Portable: ", {"bold": True, "color": PURPLE}),
             ("local[*] → YARN/standalone via --master; results written with toPandas() (no winutils on Windows).", {})]],
           size=14)

    # ---- 12 results: rules ------------------------------------------------------------
    s = d.slide("Results: Frequent Itemsets and Rules")
    d.stat(s, X0, Y0, 2.0, n(U["frequent_itemsets"]), "UCI itemsets (up to 5 items)")
    d.stat(s, X0, Y0 + 1.45, 2.0, n(U["rules"]), "UCI rules")
    d.stat(s, X0, Y0 + 2.9, 2.0, f"{U['max_lift']:.0f}", f"max lift · conf up to {pct(U['max_confidence'], 0)}")
    top = u_rules.sort_values(["confidence", "lift"], ascending=False)
    rows = []
    seen = set()
    for r in top.itertuples():
        fam = r.consequent.split()[0]
        if fam in seen:
            continue
        seen.add(fam)
        rows.append([r.antecedent.replace(" | ", " + ").title(), r.consequent.title(), pct(r.confidence, 0), f"{r.lift:.0f}"])
        if len(rows) == 5:
            break
    d.text(s, 3.0, Y0 - 0.05, 9.7, 0.4, "Strongest UCI rules (one per product family)", size=15, bold=True, color=PURPLE)
    d.table(s, 3.0, Y0 + 0.4, 9.73, ["If customer buys", "Then also buys", "Conf.", "Lift"], rows,
            col_w=[4.9, 3.23, 0.8, 0.8], size=11, row_h=0.6)
    d.text(s, 3.0, Y0 + 4.15, 9.7, 0.5,
           f"Groceries: {G['rules']} rules, max confidence {pct(G['max_confidence'], 0)}, max lift {G['max_lift']:.1f} — real grocery associations are weak",
           size=13, color=INK2)

    # ---- 13 recommender ----------------------------------------------------------------
    s = d.slide("Results: Recommendations on Unseen Data",
                "Rules mined on the first 80% of transactions (by date); one item hidden from each later basket.")
    ks = sorted(urh)
    d.bar_chart(s, X0, Y0, 7.4, 4.6, [f"Top-{k}" for k in ks],
                [("Association rules", [urh[k]["hit_rate_rules"] for k in ks]),
                 ("Popularity baseline", [urh[k]["hit_rate_popularity"] for k in ks])],
                [BLUE, ORANGE], title="UCI hit rate (hidden item found in top-k)", number_format="0%",
                label_fmt="0.0%", legend=True)
    d.stat(s, 8.4, Y0 + 0.1, 4.3, f"{urh[5]['hit_rate_rules'] / urh[5]['hit_rate_popularity']:.1f}×",
           f"UCI Hit@5: {pct(urh[5]['hit_rate_rules'])} vs {pct(urh[5]['hit_rate_popularity'])} popularity")
    d.stat(s, 8.4, Y0 + 1.6, 4.3, "≈ 1.0×",
           f"Groceries Hit@5: {pct(grh[5]['hit_rate_rules'])} vs {pct(grh[5]['hit_rate_popularity'])}",
           color=ORANGE)
    d.text(s, 8.4, Y0 + 3.1, 4.3, 1.5,
           "Weak grocery rules (lift ≤ 2.2) add almost nothing over popularity — a finding the paper's toy data could not show.",
           size=14, color=INK)

    # ---- 14 layout -----------------------------------------------------------------------
    s = d.slide("Results: Optimised Store Layout",
                "Louvain communities on a lift-weighted product graph; shelf order follows the strongest lift.")
    d.image_fit(s, fig("groceries", "layout.png"), X0 - 0.3, Y0 - 0.1, 8.7, 4.75)
    d.stat(s, 9.0, Y0, 3.7, f"{ul['improvement_factor']:.0f}×",
           f"UCI: {pct(ul['copurchase_within_zone_optimised'], 0)} of co-purchases in one zone vs "
           f"{pct(ul['copurchase_within_zone_random'], 0)} random")
    d.stat(s, 9.0, Y0 + 1.6, 3.7, f"{gl['improvement_factor']:.1f}×",
           f"Groceries: {pct(gl['copurchase_within_zone_optimised'], 0)} vs {pct(gl['copurchase_within_zone_random'], 0)} random",
           color=ORANGE)
    d.text(s, 9.0, Y0 + 3.2, 3.7, 1.4, f"{ul['zones']} UCI zones · {gl['zones']} grocery aisles", size=14, color=INK2)

    # ---- 15 paper comparison ----------------------------------------------------------------
    s = d.slide("Paper Comparison")
    d.table(s, X0, Y0, 12.1, ["Aspect", "Kumar et al. 2024", "This project"], [
        ["Data", "10 items · 30 transactions", f"{n(up['raw_rows'] + gp['raw_rows'])} rows · {n(up['transactions'] + gp['transactions'])} baskets"],
        ["Platform", "Python + HTML/CSS", "Apache Spark (SQL, MLlib, RDD) + Streamlit"],
        ["Fair comparison", "Not reported", "Identical itemsets verified, 35 tests"],
        ["Fastest", "Eclat", f"Eclat ({ub['Apriori'] / ub['Eclat']:.1f}× faster than Apriori on UCI) ✓"],
        ["Strongest rule", "100% confidence (toy)", f"{pct(U['max_confidence'], 0)} conf. (UCI), {pct(G['max_confidence'], 0)} (Groceries)"],
        ["Layout", "Manual grouping", f"Algorithmic: {ul['improvement_factor']:.0f}× / {gl['improvement_factor']:.1f}× vs random"],
        ["Recommendations", "Not evaluated", f"Hit@5 {pct(urh[5]['hit_rate_rules'])} vs {pct(urh[5]['hit_rate_popularity'])} baseline"],
    ], col_w=[2.4, 3.6, 6.1], size=14, row_h=0.56)

    # ---- 16 performance ---------------------------------------------------------------------
    s = d.slide("Performance Evaluation",
                "Same input, same absolute support count, unlimited itemset length, identical outputs; "
                f"median of {U['environment']['repeats']} runs.")
    algos = ["Apriori", "FP-Growth", "Eclat"]
    d.bar_chart(s, X0, Y0, 4.6, 4.6, algos, [("seconds", [ub[a] for a in algos])], [ALGO[a] for a in algos],
                title=f"UCI at {pct(up['min_support'], 0)} support (s)", number_format="0.0", label_fmt="0.00")
    sw = u_sweep.pivot_table(index="min_support", columns="algorithm", values="seconds").sort_index(ascending=False)
    d.line_chart(s, 5.4, Y0, 7.33, 4.6, [f"{v * 100:g}%" for v in sw.index],
                 [(a, list(sw[a])) for a in algos], [ALGO[a] for a in algos],
                 title="UCI time (s) as minimum support falls")

    # ---- 17 observations + spark -----------------------------------------------------------
    s = d.slide("Observations and Spark Execution")
    obs = [f"Eclat fastest on both datasets ({ub['Apriori'] / ub['Eclat']:.1f}× vs Apriori on UCI) — agrees with the paper",
           f"Apriori degrades fastest as support falls; {crossover_text(u_sweep)}",
           "All algorithms return identical itemsets → choice is purely performance",
           "Time grows ~proportionally with data size; support threshold dominates cost",
           "Lift must accompany confidence: most grocery rules just point to whole milk"]
    d.card(s, X0, Y0, 6.3, 4.6, "Key observations", obs, size=14)
    sp_rows = []
    for name, S in (("UCI", U), ("Groceries", G)):
        if S["spark"]:
            for algo, sec in S["spark"]["median_seconds"].items():
                sp_rows.append([name, algo, f"{sec:.2f}"])
    if sp_rows:
        m = U["spark"] or G["spark"]
        d.text(s, 7.15, Y0 - 0.05, 5.6, 0.4, f"Spark {m['spark_version']} · {m['master']} · {m['partitions']} partitions",
               size=14, bold=True, color=PURPLE)
        d.table(s, 7.15, Y0 + 0.4, 5.58, ["Dataset", "Spark algorithm", "Median s"], sp_rows,
                col_w=[1.4, 2.8, 1.38], size=12, row_h=0.45)
    else:
        d.card(s, 7.15, Y0, 5.58, 4.6, "Spark run",
               ["spark-submit spark_pipeline.py",
                "Measures FP-Growth (MLlib), Apriori (RDD), Eclat (RDD)",
                "Partition experiment: 2 / 4 / 8",
                "Volume experiment: data ×1 / ×2 / ×4",
                "Then: python scripts/build_slides.py puts the timings here"],
               fill=RGBColor(0xFD, 0xEE, 0xE6), title_color=RGBColor(0xB4, 0x4B, 0x12), size=14)

    # ---- 18 tools + responsible use --------------------------------------------------------
    s = d.slide("Tools and Responsible Use")
    d.card(s, X0, Y0, 5.0, 4.6, "Tools",
           ["Apache Spark / PySpark (SQL, MLlib, RDD)", "Python · pandas · NetworkX",
            "Matplotlib · Streamlit dashboard", "pytest (35 tests)", "Git / GitHub"], size=15)
    d.card(s, X0 + 5.3, Y0, 6.8, 4.6, "Responsible use",
           ["Public, pseudonymised data; outputs aggregated over ≥15 / ≥198 baskets",
            "CC BY 4.0 dataset credited; sources cited",
            "Negative results reported (grocery recommender ≈ popularity)",
            "Transparent rules — every recommendation shows its rule",
            "Watch popularity bias; re-mine regularly",
            "Fixed seeds and tests → reproducible numbers"],
           fill=RGBColor(0xE0, 0xF6, 0xF0), title_color=RGBColor(0x00, 0x6E, 0x58), size=14)

    # ---- 19 conclusion -------------------------------------------------------------------------
    s = d.slide("Conclusion & Q&A")
    d.text(s, X0, Y0, 7.4, 4.6,
           [f"Reproduced the paper's workflow on {n(up['raw_rows'] + gp['raw_rows'])} real rows, on Apache Spark",
            "Verified, fair comparison: Eclat is the most efficient algorithm",
            f"UCI rules drive a recommender {urh[5]['hit_rate_rules'] / urh[5]['hit_rate_popularity']:.0f}× better than popularity "
            f"and a layout {ul['improvement_factor']:.0f}× better than random",
            "On grocery data the associations are weak — value depends on rule strength",
            "Future work: multi-node cluster runs, streaming updates, online A/B test"],
           size=16, bullets=True, space_after=10)
    q = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(8.4), Inches(Y0 + 0.6), Inches(4.3), Inches(3.0))
    q.fill.solid()
    q.fill.fore_color.rgb = PURPLE
    q.line.fill.background()
    q.text_frame.text = "Thank you\nQuestions?"
    for p in q.text_frame.paragraphs:
        p.alignment = PP_ALIGN.CENTER
        for r in p.runs:
            r.font.size = Pt(32)
            r.font.bold = True
            r.font.color.rgb = WHITE
            r.font.name = FONT
    return d.save()


if __name__ == "__main__":
    print(build())
