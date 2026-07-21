import pandas as pd


def detect_anomalies(
    df: pd.DataFrame,
    amount_threshold: float = 10_000,
    percentage_threshold: float = 0.10,
    trend_threshold: float = 0.20,
) -> pd.DataFrame:
    result = df.copy()

    result["Amount Flag"] = (
        result["Variance Amount"].abs()
        >= amount_threshold
    )

    result["Percentage Flag"] = (
        result["Variance %"].abs()
        >= percentage_threshold
    )

    result["MoM Flag"] = (
        result["MoM %"].abs()
        >= trend_threshold
    )

    result["YoY Flag"] = (
        result["YoY %"].abs()
        >= trend_threshold
    )

    result["Zero Budget Flag"] = (
        (result["Budget"] == 0)
        & (result["Actual"] != 0)
    )

    result["Review Required"] = (
        result["Amount Flag"]
        | result["Percentage Flag"]
        | result["MoM Flag"]
        | result["YoY Flag"]
        | result["Zero Budget Flag"]
    )

    result["Anomaly Reasons"] = result.apply(
        build_anomaly_reasons,
        axis=1,
    )

    return result


def build_anomaly_reasons(row: pd.Series) -> str:
    reasons = []

    if row["Amount Flag"]:
        reasons.append("Material dollar variance")

    if row["Percentage Flag"]:
        reasons.append("Material percentage variance")

    if row["MoM Flag"]:
        reasons.append("Significant month-over-month change")

    if row["YoY Flag"]:
        reasons.append("Significant year-over-year change")

    if row["Zero Budget Flag"]:
        reasons.append("Actual expense with zero budget")

    return "; ".join(reasons)