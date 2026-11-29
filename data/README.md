# Data

| File | Source | Rows | Licence |
|---|---|---|---|
| `raw/online_retail.csv.gz` | UCI ML Repository #352 “Online Retail” (Chen, 2015), `Online Retail.xlsx` converted to CSV | 541,909 | CC BY 4.0 |
| `raw/groceries_dataset.csv` | Kaggle “Groceries dataset” (H. Dedhia) | 38,765 | public Kaggle dataset |

## UCI Online Retail columns
`InvoiceNo` (C prefix = cancellation), `StockCode`, `Description`, `Quantity`, `InvoiceDate`
(`yyyy-MM-dd HH:mm:ss`), `UnitPrice` (£), `CustomerID`, `Country`.

Cleaning (identical in pandas and Spark): drop cancellations, Quantity ≤ 0 or UnitPrice ≤ 0,
missing Description, non-product StockCodes (anything not starting with 5 digits: POST, DOT, M,
BANK CHARGES, gift vouchers…), exact duplicates. Then normalise descriptions. Basket = InvoiceNo.

## Groceries columns
`Member_number`, `Date` (`dd-MM-yyyy`), `itemDescription`.

Cleaning: drop missing values and duplicate (member, date, item) rows. Basket = Member_number + Date
(one shopping trip).
