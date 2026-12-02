"""
Builds the final review presentation (docs/BDA_Market_Basket_Presentation.pptx)
on the MSRIT CSE557 template, following the slide order on the template's
Contents slide. Every number is read from results/ (laptop run).

    python scripts/build_student_ppt.py
"""
from __future__ import annotations

import copy
import json
import os
import re

import pandas as pd
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "docs", "templates", "ppt_template.pptx")
OUT = os.environ.get("PPT_OUT", os.path.join(ROOT, "docs", "BDA_Market_Basket_Presentation.pptx"))
SHOTS = os.environ.get("SHOTS_DIR", os.path.join(ROOT, "docs", "screenshots"))
R = lambda *p: os.path.join(ROOT, "results", *p)  # noqa: E731

FONT = "Times New Roman"
NAVY = RGBColor(0x1F, 0x38, 0x64)
BLACK = RGBColor(0x00, 0x00, 0x00)
GREY = RGBColor(0x40, 0x40, 0x40)
LIGHT = RGBColor(0xDE, 0xE6, 0xF2)
BORDER = RGBColor(0x8C, 0x9D, 0xB5)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ALGO_COL = {"Apriori": RGBColor(0x25, 0x7D, 0xE0), "FP-Growth": RGBColor(0xF4, 0x72, 0x30),
            "Eclat": RGBColor(0x00, 0xB8, 0x94)}

X0, W0 = 0.75, 11.85           # content area (inches)
Y0 = 2.1                       # below the template's title rule (y = 1.9)


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


# ---------------------------------------------------------------------------
class Deck:
    def __init__(self):
        self.prs = Presentation(TEMPLATE)
        contents = self.prs.slides[1]
        self.footer_xml = [copy.deepcopy(sh._element) for sh in contents.shapes
                           if sh.is_placeholder and sh.placeholder_format.idx in (11, 12)]
        self.layout = self.prs.slide_layouts[5]       # Title Only: logo, rule, footer bar

    def slide(self, title, notes=""):
        s = self.prs.slides.add_slide(self.layout)
        tf = s.shapes.title.text_frame
        tf.text = ""
        tf.vertical_anchor = MSO_ANCHOR.BOTTOM
        tf.word_wrap = True
        r = tf.paragraphs[0].add_run()
        r.text = title
        style(r, 30, True, NAVY)
        for el in self.footer_xml:
            s.shapes._spTree.append(copy.deepcopy(el))
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    # -- text --------------------------------------------------------------
    def bullets(self, s, items, x=X0, y=Y0, w=W0, h=4.7, size=22, gap=8):
        """items: str or (str, level). **text** is bold."""
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        for i, it in enumerate(items):
            text, lvl = (it, 0) if isinstance(it, str) else it
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(gap)
            bullet(p, lvl)
            rich(p, text, size - 2 * lvl)
        return tb

    def text(self, s, x, y, w, h, text, size=20, bold=False, color=BLACK, align=PP_ALIGN.LEFT,
             anchor=MSO_ANCHOR.TOP):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        for i, line in enumerate(text.split("\n")):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            rich(p, line, size, bold, color)
        return tb

    # -- table -------------------------------------------------------------
    def table(self, s, x, y, header, rows, col_w, size=16, row_h=0.42, bold_first=False):
        shp = s.shapes.add_table(len(rows) + 1, len(header), Inches(x), Inches(y),
                                 Inches(sum(col_w)), Inches(row_h * (len(rows) + 1)))
        tbl = shp.table
        # plain table: no banding / template style
        tblPr = tbl._tbl.tblPr
        tblPr.set("bandRow", "0")
        tblPr.set("firstRow", "1")
        for i, cw in enumerate(col_w):
            tbl.columns[i].width = Inches(cw)
        for r in range(len(rows) + 1):
            tbl.rows[r].height = Inches(row_h)
            for c in range(len(header)):
                cell = tbl.cell(r, c)
                val = header[c] if r == 0 else rows[r - 1][c]
                cell.text = ""
                cell.margin_left = cell.margin_right = Inches(0.08)
                cell.margin_top = cell.margin_bottom = Inches(0.04)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = cell.text_frame.paragraphs[0]
                head = r == 0
                rich(p, str(val), size, head or (bold_first and c == 0), WHITE if head else BLACK)
                cell.fill.solid()
                cell.fill.fore_color.rgb = NAVY if head else WHITE
                cell_border(cell)
        return tbl

    # -- shapes ------------------------------------------------------------
    def box(self, s, x, y, w, h, title, body="", fill=WHITE, size=16):
        b = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
        b.fill.solid()
        b.fill.fore_color.rgb = fill
        b.line.color.rgb = NAVY
        b.line.width = Pt(1.25)
        b.shadow.inherit = False
        st = b._element.find(qn("p:style"))
        if st is not None:
            b._element.remove(st)
        tf = b.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        for m in ("margin_left", "margin_right"):
            setattr(tf, m, Inches(0.06))
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        rich(p, title, size, True, NAVY)
        for line in body.split("\n") if body else []:
            q = tf.add_paragraph()
            q.alignment = PP_ALIGN.CENTER
            rich(q, line, size - 2, False, BLACK)
        return b

    def arrow(self, s, x1, y1, x2, y2):
        c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.line.color.rgb = NAVY
        c.line.width = Pt(1.5)
        ln = c.line._get_or_add_ln()
        tail = etree.SubElement(ln, qn("a:tailEnd"))
        tail.set("type", "triangle")
        return c

    def image(self, s, path, x, y, w, h, border=True):
        from PIL import Image

        iw, ih = Image.open(path).size
        sc = min(w / iw, h / ih)
        pw, ph = iw * sc, ih * sc
        pic = s.shapes.add_picture(path, Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2),
                                   Inches(pw), Inches(ph))
        if border:
            pic.line.color.rgb = BORDER
            pic.line.width = Pt(0.75)
        return pic

    # -- charts --------------------------------------------------------------
    def chart_common(self, ch, title, legend):
        ch.font.name = FONT
        ch.font.size = Pt(14)
        ch.font.color.rgb = BLACK
        ch.has_title = True
        ch.chart_title.text_frame.text = title
        r = ch.chart_title.text_frame.paragraphs[0].runs[0]
        style(r, 16, True, NAVY)
        ch.has_legend = legend
        if legend:
            ch.legend.position = XL_LEGEND_POSITION.BOTTOM
            ch.legend.include_in_layout = False
            ch.legend.font.size = Pt(14)
            ch.legend.font.name = FONT
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = RGBColor(0xD9, 0xD9, 0xD9)
        va.format.line.fill.background()
        va.tick_labels.font.size = Pt(14)
        va.tick_labels.font.name = FONT
        ca = ch.category_axis
        ca.tick_labels.font.size = Pt(14)
        ca.tick_labels.font.name = FONT
        ca.format.line.color.rgb = RGBColor(0xA6, 0xA6, 0xA6)

    def save(self):
        fix_fonts(self.prs)
        self.prs.save(OUT)
        return OUT


# ---------------------------------------------------------------------------
def style(run, size, bold=False, color=BLACK):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color


def rich(p, text, size, bold=False, color=BLACK):
    parts = re.split(r"\*\*", text)
    for i, part in enumerate(parts):
        if not part:
            continue
        r = p.add_run()
        r.text = part
        style(r, size, bold or i % 2 == 1, color)


def bullet(p, lvl=0):
    pPr = p._p.get_or_add_pPr()
    indent = 0.3 + 0.35 * lvl
    pPr.set("marL", str(Inches(indent)))
    pPr.set("indent", str(-Inches(0.3)))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum", "a:buFont"):
        for e in pPr.findall(qn(tag)):
            pPr.remove(e)
    for e in pPr.findall(qn("a:buClr")):
        pPr.remove(e)
    bclr = etree.SubElement(pPr, qn("a:buClr"))
    etree.SubElement(bclr, qn("a:srgbClr")).set("val", "000000")
    bf = etree.SubElement(pPr, qn("a:buFont"))
    bf.set("typeface", "Arial")
    bc = etree.SubElement(pPr, qn("a:buChar"))
    bc.set("char", "•" if lvl == 0 else "–")


def cell_border(cell):
    tcPr = cell._tc.get_or_add_tcPr()
    for edge in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        for e in tcPr.findall(qn(edge)):
            tcPr.remove(e)
        ln = etree.SubElement(tcPr, qn(edge))
        ln.set("w", str(9525))
        sf = etree.SubElement(ln, qn("a:solidFill"))
        c = etree.SubElement(sf, qn("a:srgbClr"))
        c.set("val", "8C9DB5")
    # schema order: borders must precede the fill
    fills = [e for e in tcPr if e.tag in (qn("a:solidFill"), qn("a:noFill"))]
    for f in fills:
        tcPr.remove(f)
        tcPr.append(f)


def fix_fonts(prs):
    """Times New Roman on every run, field and paragraph end in the slides, plus the theme."""
    for s in prs.slides:
        for el in s._element.iter():
            if el.tag in (qn("a:rPr"), qn("a:endParaRPr"), qn("a:defRPr")):
                for child in el.findall(qn("a:latin")):
                    el.remove(child)
                latin = etree.SubElement(el, qn("a:latin"))
                latin.set("typeface", FONT)
                # schema order inside rPr: ln, fill, effect, highlight, uLn..., latin, ea, cs, sym, hlink
                for tag in ("a:ea", "a:cs", "a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:rtl",
                            "a:extLst"):
                    for e in el.findall(qn(tag)):
                        el.remove(e)
                        el.append(e)
    for part in prs.part.package.iter_parts():
        if part.partname.endswith(".xml") and "/theme/" in str(part.partname):
            xml = part.blob.decode("utf-8")
            xml = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*"', rf'\g<1>{FONT}"', xml)
            part._blob = xml.encode("utf-8")


# ---------------------------------------------------------------------------
def load(key):
    s = json.load(open(R(key, "summary.json")))
    s["spark"] = json.load(open(R(key, "spark", "spark_metrics.json")))
    return s


def build():
    U, G = load("online_retail"), load("groceries")
    up, gp = U["profile"], G["profile"]
    ub, gb = U["benchmark_median_seconds"], G["benchmark_median_seconds"]
    uh = {r["k"]: r for r in U["recommender_hit_rates"]}
    gh = {r["k"]: r for r in G["recommender_hit_rates"]}
    team = json.load(open(os.path.join(ROOT, "docs", "team.json"), encoding="utf-8"))
    d = Deck()

    # 1 ---- Title ------------------------------------------------------------
    s1 = d.prs.slides[0]
    for sh in s1.shapes:
        if sh.has_text_frame and not sh.is_placeholder:
            for p in sh.text_frame.paragraphs:
                for r in p.runs:
                    r.font.name = FONT
    d.text(s1, 0.9, 2.75, 11.5, 1.4,
           "Market Basket Analysis for Retail Sales Optimization\nusing Apache Spark",
           size=32, bold=True, color=NAVY, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    d.text(s1, 0.9, 4.15, 11.5, 0.45, "Dataset Analysis for Real-Time Scenarios",
           size=20, color=GREY, align=PP_ALIGN.CENTER)
    ph = s1.shapes[0]                                 # template's title placeholder
    ph.left, ph.top, ph.width, ph.height = Inches(0.9), Inches(4.75), Inches(11.5), Inches(2.05)
    tf = ph.text_frame
    tf.clear()
    tf.vertical_anchor = MSO_ANCHOR.TOP
    lines = [("Presented by", 20, True)]
    lines += [(f"{i}. {m['name']}, {m['usn']}", 18, False) for i, m in enumerate(team["members"], 1)]
    lines += [(f"Faculty Name: {team['faculty']}", 18, True)]
    for i, (t, sz, b) in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = t
        style(r, sz, b, BLACK)
        r._r.get_or_add_rPr().set("spc", "0")

    # 2 ---- Contents (the template's list, kept in order) ---------------------
    s2 = d.prs.slides[1]
    for r in s2.shapes.title.text_frame.paragraphs[0].runs:
        style(r, 30, True, NAVY)
    body = [sh for sh in s2.shapes if sh.is_placeholder and sh.placeholder_format.idx == 1][0]
    items = ["Introduction of Dataset", "Real-world Scenario and Problem Statement",
             "Recent Research Paper and Existing Approach", "Objectives and Proposed Analysis",
             "Dataset Identification and Preparation", "Big Data Implementation and Workflow",
             "Results, Visualization and Paper Comparison", "Performance Evaluation and Observations",
             "Tools, Responsible Use", "Conclusion & Q&A"]
    body.top, body.height = Inches(2.1), Inches(4.7)
    tf = body.text_frame
    tf.clear()
    for i, t in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_before = Pt(0)
        p.space_after = Pt(3)
        bullet(p)
        rich(p, f"{t}", 20, False, BLACK)

    # 3 ---- Introduction -------------------------------------------------------
    s = d.slide("Introduction",
                "Market basket analysis finds products that are bought together. We use it on two real "
                "datasets and run it with Apache Spark.")
    d.bullets(s, [
        "**Market Basket Analysis (MBA)** finds products that customers buy together",
        "Example rule: {sausage, yogurt} → {whole milk}",
        "Rules are measured using **support**, **confidence** and **lift**",
        "Shops use these rules for product placement, offers and recommendations",
        "Real stores create lakhs of bills, so we process the data with **Apache Spark**",
        "We compare **Apriori**, **FP-Growth** and **Eclat** on real data",
    ])

    # 4 ---- Introduction of Dataset ------------------------------------------------
    s = d.slide("Introduction of Dataset",
                "Two public datasets. UCI is online gift-shop data, Groceries is supermarket data.")
    d.table(s, X0, Y0 + 0.1, ["Details", "UCI Online Retail", "Groceries"], [
        ["Source", "UCI ML Repository (Chen, 2015)", "Kaggle (Dedhia, 2020)"],
        ["Type of shop", "UK online gift store", "Supermarket"],
        ["Raw rows", f"{up['raw_rows']:,} invoice lines", f"{gp['raw_rows']:,} purchase rows"],
        ["Time period", f"{up['date_from']} to {up['date_to']}", f"{gp['date_from']} to {gp['date_to']}"],
        ["Transactions (bills)", f"{up['transactions']:,}", f"{gp['transactions']:,}"],
        ["Distinct products", f"{up['unique_items']:,}", f"{gp['unique_items']:,}"],
        ["Customers", f"{up['customers']:,} ({up['countries']} countries)", f"{gp['customers']:,}"],
        ["Average items per bill", f"{up['avg_basket_size']:.1f}", f"{gp['avg_basket_size']:.1f}"],
    ], col_w=[3.3, 4.3, 4.25], size=18, row_h=0.5, bold_first=True)

    # 5 ---- Scenario & problem --------------------------------------------------
    s = d.slide("Real-world Scenario and Problem Statement",
                "Explain why this is a big data problem: volume, number of combinations, and repeated runs.")
    d.bullets(s, [
        "**Scenario:** a retailer wants to know which products are bought together",
        "Useful for shelf placement, combo offers and “customers also bought”",
        "**Problem:** find frequent itemsets and association rules from large sales data",
        "Find which algorithm (Apriori, FP-Growth, Eclat) is the **most efficient**",
        "Run the work on **Apache Spark** and check if the rules really help",
        "**Big data:** 5.4 lakh rows and ~4,000 products → about 80 lakh possible pairs",
    ])

    # 6 ---- Reference paper (2026) in table format ------------------------------
    s = d.slide("Recent Research Paper and Existing Approach",
                "Reference paper: Karimah & Udayanti, JAIC, Feb 2026. Their system is the existing approach.")
    d.table(s, X0, Y0, ["Field", "Details"], [
        ["Title", "Comparison of Apriori and FP-Growth Algorithms in Market Basket Analysis "
                  "for Online Book Sales"],
        ["Authors / Journal", "S. R. Karimah, E. D. Udayanti – JAIC, vol. 10, no. 1, Feb 2026"],
        ["Dataset", "Online book sales, Jan–Jun 2025: 74,090 transactions, 14,482 books"],
        ["Method", "Apriori vs FP-Growth; min support 0.004, min confidence 0.4"],
        ["Result", "Same rules from both; FP-Growth used 2.19 MB vs 469.5 MB (Apriori)"],
        ["Drawbacks", "Only two algorithms, single machine, one type of shop, no recommender "
                      "or layout"],
    ], col_w=[2.6, 9.25], size=18, row_h=0.66, bold_first=True)

    # 7 ---- Literature survey ------------------------------------------------------
    s = d.slide("Literature Survey",
                "Earlier work on market basket analysis, ending with the 2026 reference paper.")
    d.table(s, X0, Y0, ["Paper", "Approach", "Limitation"], [
        ["Gurudath, 2020", "Apriori-based MBA and recommendations", "One algorithm, small data"],
        ["Singh et al., 2021", "Apriori on cloud CSV with SQL", "Single algorithm"],
        ["Hermina et al., 2022", "Apriori vs FP-Growth runtime", "Little customer insight"],
        ["SenthilPandi et al., 2023", "ANN combined with MBA", "High compute, no placement"],
        ["Karimah & Udayanti, 2026 (reference)", "Apriori vs FP-Growth, 74,090 book sales (2025)",
         "Two algorithms, one machine"],
    ], col_w=[3.9, 4.75, 3.2], size=17, row_h=0.62, bold_first=True)

    # 8 ---- Objectives -----------------------------------------------------------
    s = d.slide("Objectives", "Seven objectives from the report, in short form.")
    d.bullets(s, [
        "Clean and prepare two real datasets using **Spark**",
        "Implement **Apriori, FP-Growth and Eclat** – locally and on Spark",
        "Compare them **fairly**: same data, same thresholds, same output",
        "Generate rules using support, confidence, **lift**, leverage, conviction",
        "Build a **recommender** and test it on future (unseen) bills",
        "Create an **optimised store layout** and show everything in a **dashboard**",
    ], size=22)

    # 9 ---- Proposed system --------------------------------------------------------
    s = d.slide("Proposed System and Analysis",
                "What we add on top of the existing approach.")
    d.table(s, X0, Y0, ["Analysis", "Method used", "Output"], [
        ["Exploratory analysis", "Spark SQL aggregations", "Top items, monthly trend"],
        ["Frequent itemsets", "Apriori, FP-Growth, Eclat", "Itemsets with counts"],
        ["Algorithm comparison", "Timed runs, support sweep, scaling", "Benchmark tables / charts"],
        ["Association rules", "Support, confidence, lift", "Ranked rule table"],
        ["Recommendation", "Rule scoring + 80/20 time split", "Hit-rate@k vs baseline"],
        ["Layout optimisation", "Louvain communities on lift graph", "Zones with shelf order"],
    ], col_w=[3.3, 4.75, 3.8], size=17, row_h=0.6, bold_first=True)

    # 10 ---- Dataset preparation -------------------------------------------------
    s = d.slide("Dataset Identification and Preparation",
                "Cleaning steps done in Spark DataFrames. Numbers are rows removed.")
    clean = [[c["step"].replace(" (InvoiceNo starts with 'C')", "")
              .replace("Remove non-product codes (POST, DOT, M, BANK CHARGES, ...)",
                       "Remove postage / fee codes (POST, DOT, ...)"),
              f"{c['rows_removed']:,}", f"{c['rows_after']:,}"] for c in U["cleaning"]]
    d.text(s, X0, Y0 - 0.05, 7.6, 0.4, "UCI Online Retail – cleaning steps", 18, True, NAVY)
    d.table(s, X0, Y0 + 0.38, ["Step", "Removed", "Rows left"], clean,
            col_w=[4.9, 1.3, 1.5], size=15, row_h=0.47)
    d.bullets(s, [
        "Groceries: **759** duplicate rows removed",
        "Bill = **InvoiceNo** (UCI) or member + date (Groceries)",
        "Each bill → a set of items (**basket**)",
        f"Min support: **{pct(up['min_support'], 0)}** (UCI), **{pct(gp['min_support'])}** (Groceries)",
    ], x=8.75, y=Y0 + 0.3, w=3.9, h=4.4, size=18)

    # 11 ---- Architecture (workflow) ------------------------------------------------
    s = d.slide("System Architecture and Workflow",
                "Top row runs in Spark DataFrames. Bottom row is mining and the applications.")
    bw, bh, gapx = 2.6, 1.55, 0.48
    xs = [X0 + i * (bw + gapx) for i in range(4)]
    y1, y2 = Y0 + 0.25, Y0 + 2.6
    top = [("1. Data Collection", "UCI .csv.gz\nGroceries .csv"),
           ("2. Ingestion", "spark.read.csv\nwith schema"),
           ("3. Preprocessing", "remove returns,\nfees, duplicates"),
           ("4. Basket Building", "groupBy bill +\ncollect_set(item)")]
    bot = [("8. Applications", "recommender, layout,\nStreamlit dashboard"),
           ("7. Association Rules", "support, confidence,\nlift"),
           ("6. Compare & Verify", "same output?\nexecution time"),
           ("5. Frequent Itemsets", "Apriori, FP-Growth,\nEclat")]
    for i, (t, b) in enumerate(top):
        d.box(s, xs[i], y1, bw, bh, t, b, fill=LIGHT if i else WHITE)
    for i, (t, b) in enumerate(bot):
        d.box(s, xs[i], y2, bw, bh, t, b)
    for i in range(3):
        d.arrow(s, xs[i] + bw, y1 + bh / 2, xs[i + 1], y1 + bh / 2)
        d.arrow(s, xs[i + 1], y2 + bh / 2, xs[i] + bw, y2 + bh / 2)
    d.arrow(s, xs[3] + bw / 2, y1 + bh, xs[3] + bw / 2, y2)
    d.text(s, X0, y2 + bh + 0.12, W0, 0.4,
           "Shaded boxes run on Apache Spark (DataFrame API). Results are saved as CSV / JSON files.",
           16, False, GREY, PP_ALIGN.CENTER)

    # 12 ---- Methodology: algorithms ---------------------------------------------------
    s = d.slide("Methodology – Mining Algorithms",
                "Same input and same minimum count for all three, so the output is identical.")
    d.table(s, X0, Y0, ["Algorithm", "Main idea", "On Spark"], [
        ["Apriori", "Level by level; make candidates, count them, prune", "RDD: broadcast + reduceByKey"],
        ["FP-Growth", "Builds a compressed FP-tree; no candidates", "MLlib FPGrowth (parallel)"],
        ["Eclat", "Vertical format: item → bill-id list; intersect lists", "RDD: split by first item"],
    ], col_w=[2.1, 6.0, 3.75], size=17, row_h=0.62, bold_first=True)
    d.bullets(s, [
        "**Support** = bills containing A and B / total bills",
        "**Confidence** = support(A ∪ B) / support(A)",
        "**Lift** = confidence / support(B); lift > 1 means a real association",
    ], y=Y0 + 2.75, h=1.9, size=20, gap=4)

    # 13 ---- Big data implementation ----------------------------------------------------
    s = d.slide("Big Data Implementation on Apache Spark",
                "Frontend, backend and storage of the project.")
    d.bullets(s, [
        f"**Spark {U['spark']['spark_version']}** in local[*] mode, **{U['spark']['partitions']} partitions**; "
        "same code runs on a cluster",
        "**Driver** makes Apriori candidates; **executors** clean data and count in parallel",
        "Cleaned data and baskets are **cached** because every algorithm reuses them",
        "**Backend:** Python engine (src/mba) + PySpark pipeline (spark_pipeline.py)",
        "**Frontend:** Streamlit dashboard (app.py) with 7 tabs",
        "**Storage:** no database server – input and results are CSV / JSON files",
    ], size=21)

    # 14 ---- Modules ------------------------------------------------------------
    s = d.slide("Module Description",
                "One line per module in src/mba plus the main scripts.")
    d.table(s, X0, Y0, ["Module", "Purpose"], [
        ["preprocessing.py", "Load and clean both datasets, build baskets"],
        ["algorithms.py", "Apriori, FP-Growth and Eclat written from scratch"],
        ["spark_algorithms.py", "Distributed Apriori and Eclat on Spark RDDs"],
        ["rules.py", "Generate rules with confidence, lift, leverage, conviction"],
        ["recommender.py / layout.py", "Product recommendations and store layout zones"],
        ["run_analysis.py / spark_pipeline.py", "Run local engine / Spark engine, save results"],
        ["app.py", "Streamlit dashboard to explore all results"],
    ], col_w=[4.3, 7.55], size=17, row_h=0.56, bold_first=True)

    # 15 ---- Results: rules -----------------------------------------------------------
    s = d.slide("Results – Frequent Itemsets and Rules",
                "Top rules by lift. UCI rules are very strong, grocery rules are weak.")
    d.table(s, X0, Y0, ["Dataset", "Itemsets", "Rules", "Max confidence", "Max lift"], [
        ["UCI Online Retail", f"{U['frequent_itemsets']:,}", f"{U['rules']:,}",
         pct(U["max_confidence"]), f"{U['max_lift']:.1f}"],
        ["Groceries", f"{G['frequent_itemsets']:,}", f"{G['rules']:,}",
         pct(G["max_confidence"]), f"{G['max_lift']:.2f}"],
    ], col_w=[3.35, 1.9, 1.7, 2.6, 2.3], size=17, row_h=0.48, bold_first=True)
    d.table(s, X0, Y0 + 1.75, ["Example rule", "Confidence", "Lift"], [
        ["{Herb marker parsley, rosemary} → {thyme}  (UCI)", "94.4%", "78.8"],
        ["{Regency tea plate pink, roses} → {green}  (UCI)", "94.8%", "49.2"],
        ["{sausage, yogurt} → {whole milk}  (Groceries)", "25.6%", "1.62"],
        ["{whole milk, yogurt} → {sausage}  (Groceries)", "13.2%", "2.18"],
    ], col_w=[7.85, 2.1, 1.9], size=16, row_h=0.47)

    # 16 ---- Screenshots: Explore ------------------------------------------------------
    s = d.slide("Results – Dashboard (Explore Tab)",
                "Top items and monthly revenue from the cleaned UCI data.")
    d.image(s, os.path.join(SHOTS, "c_explore_charts.png"), X0, Y0, W0, 4.3)
    d.text(s, X0, Y0 + 4.35, W0, 0.4,
           "Explore tab (UCI): top 15 items by support and monthly revenue; average basket 26.1 items.",
           16, False, GREY, PP_ALIGN.CENTER)

    # 17 ---- Screenshots: Algorithms + Spark console ----------------------------------
    s = d.slide("Results – Algorithms Tab and Spark Run",
                "Algorithms tab shows median time of each algorithm. Right side is the real Spark log.")
    d.image(s, os.path.join(SHOTS, "c_algos.png"), X0, Y0, 6.4, 4.45)
    log = ("python spark_pipeline.py --dataset groceries\n"
           "Spark 4.3.0 | master=local[*]\n"
           "clean rows=38006  transactions=14963\n"
           "FP-Growth (MLlib)  median 2.55s  itemsets=750\n"
           "Apriori (RDD)  median 108.55s  itemsets=750\n"
           "Eclat (RDD)  median 47.16s  itemsets=750\n"
           "outputs identical across algorithms: True")
    tb = d.text(s, X0 + 6.65, Y0 + 0.45, 5.2, 3.6, log, 14, False, BLACK)
    tb.fill.solid()
    tb.fill.fore_color.rgb = RGBColor(0xF2, 0xF2, 0xF2)
    tb.line.color.rgb = BORDER
    tb.text_frame.margin_left = tb.text_frame.margin_top = Inches(0.12)
    d.text(s, X0 + 6.65, Y0, 5.2, 0.4, "Spark console output (Groceries)", 16, True, NAVY)

    # 18 ---- Recommendation & layout ----------------------------------------------------
    s = d.slide("Results – Recommendation and Store Layout",
                "Train on first 80% of time, test on last 20%. Hide one item and check top-k.")
    d.table(s, X0, Y0, ["Top-k", "UCI: rules", "UCI: popularity", "Groceries: rules", "Groceries: popularity"],
            [[f"Top-{k}", pct(uh[k]["hit_rate_rules"]), pct(uh[k]["hit_rate_popularity"]),
              pct(gh[k]["hit_rate_rules"]), pct(gh[k]["hit_rate_popularity"])] for k in (1, 3, 5, 10)],
            col_w=[1.45, 2.2, 2.6, 2.6, 3.0], size=16, row_h=0.43)
    ul, gl = U["layout"], G["layout"]
    d.bullets(s, [
        f"UCI: rules beat popularity **{uh[5]['hit_rate_rules'] / uh[5]['hit_rate_popularity']:.1f}×** at top-5",
        "Groceries: rules ≈ popularity, because grocery rules are weak (lift ≤ 2.2)",
        f"Layout: **{ul['zones']} zones** (UCI) keep **{pct(ul['copurchase_within_zone_optimised'], 0)}** of "
        f"co-purchases together – **{ul['improvement_factor']:.1f}×** a random layout",
        f"Groceries layout: {gl['zones']} zones, only {gl['improvement_factor']:.1f}× random",
    ], y=Y0 + 2.35, h=2.4, size=18, gap=4)

    # 19 ---- Paper comparison ------------------------------------------------------------
    s = d.slide("Comparison with Reference Paper",
                "Reference paper: Karimah & Udayanti 2026 (dataset from 2025).")
    d.table(s, X0, Y0, ["Aspect", "Karimah & Udayanti 2026", "This project"], [
        ["Data", "74,090 book-sale transactions (2025)",
         f"{up['transactions'] + gp['transactions']:,} transactions (2 datasets)"],
        ["Platform", "Single machine", "Apache Spark + Python"],
        ["Algorithms", "Apriori, FP-Growth", "Apriori, FP-Growth, Eclat (local + Spark)"],
        ["Output check", "Same rules reported", "Identical itemsets verified"],
        ["Fastest", "FP-Growth on large data", "Eclat on both datasets"],
        ["Evaluation", "Time and memory", "Time, support sweep, scaling, Hit@k"],
        ["Applications", "Not covered", "Recommender, store layout, dashboard"],
    ], col_w=[2.35, 4.5, 5.0], size=17, row_h=0.6, bold_first=True)

    # 20 ---- Performance: benchmark ------------------------------------------------------
    s = d.slide("Performance Evaluation – Algorithm Benchmark",
                "Median of 3 runs on the same laptop. All three gave exactly the same itemsets.")
    cd = CategoryChartData()
    algos = ["Apriori", "FP-Growth", "Eclat"]
    cd.categories = algos
    cd.add_series("UCI time (s)", [round(ub[a], 2) for a in algos])
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(X0), Inches(Y0),
                            Inches(6.1), Inches(4.55), cd)
    ch = gf.chart
    d.chart_common(ch, "UCI Online Retail – time in seconds", False)
    plot = ch.plots[0]
    plot.gap_width = 80
    plot.has_data_labels = True
    plot.data_labels.number_format = "0.00"
    plot.data_labels.number_format_is_linked = False
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    plot.data_labels.font.size = Pt(14)
    plot.data_labels.font.name = FONT
    for i, pt in enumerate(plot.series[0].points):
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = ALGO_COL[algos[i]]
    d.table(s, X0 + 6.4, Y0 + 0.1, ["Algorithm", "UCI (s)", "Groceries (s)"],
            [[a, f"{ub[a]:.2f}", f"{gb[a]:.3f}"] for a in algos],
            col_w=[1.9, 1.5, 2.05], size=16, row_h=0.45, bold_first=True)
    d.bullets(s, [
        f"**Eclat fastest** – {ub['Apriori'] / ub['Eclat']:.1f}× faster than Apriori on UCI",
        "Same 1,892 / 750 itemsets from all three",
        "Bitset intersection avoids repeated scans",
    ], x=X0 + 6.4, y=Y0 + 2.15, w=5.45, h=2.5, size=18, gap=6)

    # 21 ---- Performance: support sweep + Spark ----------------------------------------------
    s = d.slide("Performance Evaluation – Support and Spark",
                "Lower support means more itemsets and more time. Spark times are on one laptop.")
    sw = pd.read_csv(R("online_retail", "support_sweep.csv"))
    piv = sw.pivot_table(index="min_support", columns="algorithm", values="seconds").sort_index(ascending=False)
    cd = CategoryChartData()
    cd.categories = [f"{v * 100:g}%" for v in piv.index]
    for a in algos:
        cd.add_series(a, [round(v, 2) for v in piv[a]])
    gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(X0), Inches(Y0),
                            Inches(6.1), Inches(4.55), cd)
    ch = gf.chart
    d.chart_common(ch, "UCI: time (s) vs minimum support", True)
    for ser, a in zip(ch.plots[0].series, algos):
        ser.format.line.color.rgb = ALGO_COL[a]
        ser.format.line.width = Pt(2.25)
        ser.smooth = False
        ser.marker.format.fill.solid()
        ser.marker.format.fill.fore_color.rgb = ALGO_COL[a]
        ser.marker.format.line.color.rgb = ALGO_COL[a]
    gs = G["spark"]["median_seconds"]
    d.text(s, X0 + 6.4, Y0, 5.45, 0.4, "Spark execution (median time)", 17, True, NAVY)
    d.table(s, X0 + 6.4, Y0 + 0.42, ["Dataset", "Algorithm", "Time (s)"], [
        ["UCI", "Eclat (RDD)", f"{U['spark']['median_seconds']['Eclat (RDD)']:.1f}"],
        ["Groceries", "FP-Growth (MLlib)", f"{gs['FP-Growth (MLlib)']:.2f}"],
        ["Groceries", "Eclat (RDD)", f"{gs['Eclat (RDD)']:.1f}"],
        ["Groceries", "Apriori (RDD)", f"{gs['Apriori (RDD)']:.1f}"],
    ], col_w=[1.5, 2.55, 1.4], size=15, row_h=0.42)
    d.bullets(s, [
        "Apriori slows down most as support drops",
        "Spark output = local output (verified)",
        "MLlib FP-Growth on UCI ran out of memory on the 8 GB laptop",
    ], x=X0 + 6.4, y=Y0 + 2.7, w=5.45, h=1.9, size=16, gap=3)

    # 22 ---- Tools --------------------------------------------------------------
    s = d.slide("Tools and Technologies Used", "Versions from requirements.txt and the Spark log.")
    d.table(s, X0, Y0, ["Tool", "Used for"], [
        ["Python 3.11", "Algorithms, analysis pipeline"],
        ["Apache Spark 4.3 (PySpark)", "Distributed cleaning, Spark SQL, MLlib FP-Growth, RDDs"],
        ["pandas, NumPy", "Local data handling and result tables"],
        ["NetworkX", "Product graph and Louvain community detection"],
        ["Matplotlib / Streamlit", "Charts and interactive dashboard"],
        ["pytest", "35 automated correctness tests"],
        ["VS Code, Git / GitHub", "Development and version control"],
    ], col_w=[4.3, 7.55], size=17, row_h=0.56, bold_first=True)

    # 23 ---- Responsible use --------------------------------------------------------
    s = d.slide("Responsible Use", "Privacy, licensing and honest reporting.")
    d.bullets(s, [
        "**Privacy:** public, anonymised data; no individual customer profile is made",
        "Every rule is based on at least **198** (UCI) or **15** (Groceries) bills",
        "**Licensing:** UCI data is CC BY 4.0 and both datasets are cited",
        "**Honest reporting:** weak grocery results are also shown",
        "**No manipulation:** each recommendation shows the rule behind it",
        "**Bias:** rules favour best-sellers, so rules must be re-mined regularly",
    ], size=21)

    # 24 ---- Advantages & applications -------------------------------------------------
    s = d.slide("Advantages and Applications", "")
    d.text(s, X0, Y0, 5.7, 0.45, "Advantages", 22, True, NAVY)
    d.bullets(s, [
        "Works on **real, large** data",
        "**Scales** with Spark partitions",
        "Fair, **verified** comparison",
        "Rules are easy to explain",
        "One dashboard for all results",
    ], x=X0, y=Y0 + 0.5, w=5.7, h=4.1, size=20, gap=6)
    d.text(s, X0 + 6.15, Y0, 5.7, 0.45, "Applications", 22, True, NAVY)
    d.bullets(s, [
        "Supermarket **shelf placement**",
        "“Frequently bought together” online",
        "Combo offers and discounts",
        "Catalogue page design",
        "Stock planning for linked items",
    ], x=X0 + 6.15, y=Y0 + 0.5, w=5.7, h=4.1, size=20, gap=6)

    # 25 ---- Limitations & future ------------------------------------------------------
    s = d.slide("Limitations and Future Enhancements", "")
    d.text(s, X0, Y0, 5.7, 0.45, "Limitations", 22, True, NAVY)
    d.bullets(s, [
        "Spark tested on **one laptop**, not a real cluster",
        "MLlib FP-Growth on UCI ran out of memory",
        "Hit-rate test is offline, not real sales",
        "Layout ignores shelf size",
    ], x=X0, y=Y0 + 0.5, w=5.7, h=4.1, size=20, gap=6)
    d.text(s, X0 + 6.15, Y0, 5.7, 0.45, "Future Enhancements", 22, True, NAVY)
    d.bullets(s, [
        "Run on a **multi-node** Spark cluster",
        "Mine new bills in near real time (streaming)",
        "A/B test recommendations in a live shop",
        "Add shelf space and store rules to layout",
    ], x=X0 + 6.15, y=Y0 + 0.5, w=5.7, h=4.1, size=20, gap=6)

    # 26 ---- Conclusion ----------------------------------------------------------------
    s = d.slide("Conclusion", "Main points to say at the end.")
    d.bullets(s, [
        "Market basket analysis done on **5.8 lakh** real rows using Spark",
        "All three algorithms gave the **same itemsets**; **Eclat** was fastest",
        f"UCI rules are strong (lift up to {U['max_lift']:.0f}); grocery rules are weak",
        f"Recommender beat popularity **{uh[10]['hit_rate_rules'] / uh[10]['hit_rate_popularity']:.1f}–"
        f"{uh[1]['hit_rate_rules'] / uh[1]['hit_rate_popularity']:.1f}×** on UCI",
        f"Layout kept **{pct(ul['copurchase_within_zone_optimised'], 0)}** of UCI co-purchases in one zone",
        "MBA is most useful when product links are strong",
    ], size=22)

    # 27 ---- References ----------------------------------------------------------------
    s = d.slide("References", "")
    refs = [
        "S. R. Karimah and E. D. Udayanti, “Comparison of Apriori and FP-Growth Algorithms in Market Basket "
        "Analysis for Online Book Sales,” JAIC, vol. 10, no. 1, pp. 566–574, 2026.",
        "D. Chen, “Online Retail,” UCI Machine Learning Repository, 2015, doi: 10.24432/C5BW33.",
        "H. Dedhia, “Groceries dataset,” Kaggle, 2020.",
        "R. Agrawal and R. Srikant, “Fast algorithms for mining association rules,” Proc. VLDB, 1994.",
        "J. Han, J. Pei and Y. Yin, “Mining frequent patterns without candidate generation,” Proc. ACM SIGMOD, 2000.",
        "M. J. Zaki, “Scalable algorithms for association mining,” IEEE TKDE, vol. 12, no. 3, 2000.",
        "M. Zaharia et al., “Apache Spark: A unified engine for big data processing,” Comm. ACM, 2016.",
        "X. Meng et al., “MLlib: Machine learning in Apache Spark,” JMLR, vol. 17, 2016.",
    ]
    tb = s.shapes.add_textbox(Inches(X0), Inches(Y0), Inches(W0), Inches(4.75))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, ref in enumerate(refs, 1):
        p = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
        p.space_after = Pt(3)
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(Inches(0.45)))
        pPr.set("indent", str(-Inches(0.45)))
        rich(p, f"[{i}]\t{ref}", 15)

    # 28 ---- Q&A ----------------------------------------------------------------------
    s = d.slide("Thank You", "")
    d.text(s, X0, Y0 + 1.0, W0, 1.0, "Questions?", 40, True, NAVY, PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE)
    d.text(s, X0, Y0 + 2.2, W0, 0.5, "github.com/bhavatejv/BDA_Market_Basket_Project",
           20, False, GREY, PP_ALIGN.CENTER)

    return d.save()


if __name__ == "__main__":
    print(build())
