"""Re-draw the result figures from the CSV/JSON files (no re-mining)."""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import pandas as pd
from mba import charts
from mba.preprocessing import DATASETS
for key, cfg in DATASETS.items():
    d = os.path.join(ROOT, "results", key); f = os.path.join(d, "figures")
    if not os.path.exists(d):
        continue
    s = json.load(open(os.path.join(d, "summary.json")))
    sweep = pd.read_csv(os.path.join(d, "support_sweep.csv"))
    charts.support_sweep(sweep, f"Execution time vs minimum support — {cfg['title']}", os.path.join(f, "support_sweep.png"))
    rules = pd.read_csv(os.path.join(d, "association_rules.csv"))
    charts.top_rules(rules, f"Top 10 rules by lift — {cfg['title']}", os.path.join(f, "top_rules.png"))
    charts.top_rules(rules.sort_values(["confidence", "lift"], ascending=False),
                     f"Top 10 rules by confidence — {cfg['title']}", os.path.join(f, "top_rules_confidence.png"))
    print("redrawn", key)
