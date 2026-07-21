import numpy as np
import pandas as pd


def safe_percentage(
    numerator: pd.Series,
    denominator: pd.Series,
) -> pd.Series:
    safe_denominator = denominator.abs().replace(0, np.nan)

    return numerator / safe_denominator


def determine_direction(row: pd.Series) -> str:
    variance = row["Variance Amount"]
    account_type = row.get("Account Type", "Expense")

    if variance == 0:
        return "Neutral"

    if account_type == "Revenue":
        return "Favorable" if variance > 0 else "Unfavorable"

    if account_type == "Expense":
        return "Unfavorable" if variance > 0 else "Favorable"

    return "Review"


def calculate_variances(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()

    numeric_columns = [
        "Budget",
        "Actual",
        "Prior Month",
        "Prior Year",
    ]

    for column in numeric_columns:
        result[column] = pd.to_numeric(
            result[column],
            errors="raise",
        )

    result["Variance Amount"] = (
        result["Actual"] - result["Budget"]
    )

    result["Variance %"] = safe_percentage(
        result["Variance Amount"],
        result["Budget"],
    )

    result["MoM Amount Change"] = (
        result["Actual"] - result["Prior Month"]
    )

    result["MoM %"] = safe_percentage(
        result["MoM Amount Change"],
        result["Prior Month"],
    )

    result["YoY Amount Change"] = (
        result["Actual"] - result["Prior Year"]
    )

    result["YoY %"] = safe_percentage(
        result["YoY Amount Change"],
        result["Prior Year"],
    )

    result["Variance Direction"] = result.apply(
        determine_direction,
        axis=1,
    )

    result["Abs_Variance"] = result["Variance Amount"].abs()

    return result