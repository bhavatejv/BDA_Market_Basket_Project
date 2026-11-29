"""Data cleaning and basket construction for the two real datasets.

The same cleaning rules are implemented in Spark in spark_pipeline.py; this
pandas version is used by the local engine, the tests and the dashboard.

Dataset 1 - UCI Online Retail (Chen, 2015; doi:10.24432/C5BW33)
    541,909 invoice lines from a UK online gift retailer, Dec-2010 to Dec-2011.
    Basket = one invoice (InvoiceNo).

Dataset 2 - Groceries (Kaggle "Groceries dataset", 38,765 rows)
    Same domain as the paper (grocery store). Basket = one shopping trip
    (Member_number + Date).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Dict, List

import pandas as pd

# StockCodes that are not products (postage, fees, manual adjustments, ...)
NON_PRODUCT_PATTERN = r"^\d{5}"


@dataclass
class CleaningReport:
    dataset: str
    steps: List[Dict] = field(default_factory=list)

    def add(self, step: str, rows_before: int, rows_after: int):
        self.steps.append(
            {
                "step": step,
                "rows_before": int(rows_before),
                "rows_removed": int(rows_before - rows_after),
                "rows_after": int(rows_after),
            }
        )

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.steps)


def load_online_retail(path: str):
    """Load and clean UCI Online Retail. Returns (clean_df, report)."""
    df = pd.read_csv(
        path,
        dtype={"InvoiceNo": str, "StockCode": str, "CustomerID": str},
        parse_dates=["InvoiceDate"],
    )
    rep = CleaningReport("UCI Online Retail")
    n = len(df)
    rep.add("Raw invoice lines loaded", n, n)

    before = len(df)
    df = df[~df["InvoiceNo"].str.upper().str.startswith("C")]
    rep.add("Remove cancelled invoices (InvoiceNo starts with 'C')", before, len(df))

    before = len(df)
    df = df[(df["Quantity"] > 0) & (df["UnitPrice"] > 0)]
    rep.add("Remove non-positive Quantity / UnitPrice", before, len(df))

    before = len(df)
    df = df[df["Description"].notna()]
    rep.add("Remove missing product Description", before, len(df))

    before = len(df)
    df = df[df["StockCode"].str.match(NON_PRODUCT_PATTERN, na=False)]
    rep.add("Remove non-product codes (POST, DOT, M, BANK CHARGES, ...)", before, len(df))

    before = len(df)
    df = df.drop_duplicates()
    rep.add("Remove exact duplicate lines", before, len(df))

    df = df.copy()
    df["Description"] = (
        df["Description"].astype(str).str.strip().str.upper().str.replace(r"\s+", " ", regex=True)
    )
    df["Revenue"] = df["Quantity"] * df["UnitPrice"]
    df["TransactionID"] = df["InvoiceNo"]
    df["Item"] = df["Description"]
    df["Date"] = df["InvoiceDate"]
    return df, rep


def load_groceries(path: str):
    df = pd.read_csv(path)
    rep = CleaningReport("Groceries")
    n = len(df)
    rep.add("Raw purchase rows loaded", n, n)

    before = len(df)
    df = df.dropna()
    rep.add("Remove rows with missing values", before, len(df))

    before = len(df)
    df = df.drop_duplicates()
    rep.add("Remove duplicate (member, date, item) rows", before, len(df))

    df = df.copy()
    df["itemDescription"] = df["itemDescription"].astype(str).str.strip().str.lower()
    df["Date"] = pd.to_datetime(df["Date"], format="%d-%m-%Y")
    df["TransactionID"] = df["Member_number"].astype(str) + "_" + df["Date"].dt.strftime("%Y-%m-%d")
    df["Item"] = df["itemDescription"]
    return df, rep


def build_baskets(df: pd.DataFrame) -> pd.DataFrame:
    """One row per transaction: TransactionID, Date, items (sorted list)."""
    g = df.groupby("TransactionID")
    baskets = pd.DataFrame(
        {
            "Date": g["Date"].min(),
            "items": g["Item"].apply(lambda s: sorted(set(s))),
        }
    ).reset_index()
    baskets["size"] = baskets["items"].map(len)
    return baskets.sort_values(["Date", "TransactionID"]).reset_index(drop=True)


DATASETS = {
    "online_retail": {
        "title": "UCI Online Retail",
        "file": os.path.join("data", "raw", "online_retail.csv.gz"),
        "loader": load_online_retail,
        # thresholds chosen after a support sweep (see results/*/support_sweep.csv)
        "min_support": 0.01,
        "min_confidence": 0.30,
        "min_lift": 1.0,
        "item_label": "product",
    },
    "groceries": {
        "title": "Groceries",
        "file": os.path.join("data", "raw", "groceries_dataset.csv"),
        "loader": load_groceries,
        "min_support": 0.001,
        "min_confidence": 0.05,
        "min_lift": 1.0,
        "item_label": "grocery item",
    },
}
