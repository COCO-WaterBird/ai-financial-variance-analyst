from pathlib import Path

import pandas as pd


def load_excel_file(file_path: str | Path) -> pd.DataFrame:
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    if path.suffix.lower() not in {".xlsx", ".xls"}:
        raise ValueError(f"Unsupported file type: {path.suffix}")

    df = pd.read_excel(path, sheet_name=0)

    # Check if this is a README/info sheet, try next sheet
    if df.shape[1] <= 2 and "Field" in str(df.values):
        df = pd.read_excel(path, sheet_name=1)

    return df


def load_project_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    budget_actual = load_excel_file("data/raw/budget_actual.xlsx")

    transactions = load_excel_file("data/raw/gl_transactions.xlsx")

    historical_comments = load_excel_file("data/raw/historical_comments.xlsx")

    return budget_actual, transactions, historical_comments