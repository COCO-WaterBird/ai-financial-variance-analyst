import numpy as np
import pandas as pd


def get_supporting_transactions(
    transactions: pd.DataFrame,
    variance_row: pd.Series,
    top_n: int = 10,
) -> pd.DataFrame:
    filtered = transactions[
        (transactions["Entity"] == variance_row["Entity"])
        & (
            transactions["Department"]
            == variance_row["Department"]
        )
        & (
            transactions["Cost Center"]
            == variance_row["Cost Center"]
        )
        & (
            transactions["Account"].astype(str)
            == str(variance_row["Account"])
        )
    ].copy()

    # Also filter by project if both transaction_df and variance_row have a Project column
    proj_col = next((c for c in variance_row.index
                     if c.lower() in ("project", "project id", "project name", "projectcode", "project_code")), None)
    if proj_col and proj_col in filtered.columns:
        filtered = filtered[filtered[proj_col].astype(str) == str(variance_row.get(proj_col, ""))]

    filtered["Absolute Amount"] = filtered["Amount"].abs()

    filtered = filtered.sort_values(
        by="Absolute Amount",
        ascending=False,
    )

    variance_amount = variance_row["Variance Amount"]

    filtered["Variance Contribution %"] = np.where(
        variance_amount != 0,
        filtered["Amount"] / variance_amount,
        np.nan,
    )

    return filtered.head(top_n)


def add_transaction_flags(
    transactions: pd.DataFrame,
    large_transaction_threshold: float = 10_000,
) -> pd.DataFrame:
    result = transactions.copy()

    result["Large Transaction Flag"] = (
        result["Amount"].abs()
        >= large_transaction_threshold
    )

    result["Missing PO Flag"] = (
        result["PO Number"].isna()
        | (result["PO Number"].astype(str).str.strip() == "")
    )

    result["Manual Journal Flag"] = (
        result.get("Journal Type", "")
        == "Manual"
    )

    return result