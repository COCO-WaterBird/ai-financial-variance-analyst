import pandas as pd


BUDGET_REQUIRED_COLUMNS = {
    "Month",
    "Entity",
    "Department",
    "Cost Center",
    "Account",
    "Account Name",
    "Budget",
    "Actual",
    "Prior Month",
    "Prior Year",
}

TRANSACTION_REQUIRED_COLUMNS = {
    "Posting Date",
    "Entity",
    "Department",
    "Cost Center",
    "Account",
    "Vendor",
    "Amount",
    "Description",
    "Journal ID",
}


def validate_columns(
    df: pd.DataFrame,
    required_columns: set[str],
    dataset_name: str,
) -> None:
    missing = required_columns - set(df.columns)

    if missing:
        raise ValueError(
            f"{dataset_name} is missing columns: {sorted(missing)}"
        )


def validate_budget_actual(df: pd.DataFrame) -> None:
    validate_columns(
        df,
        BUDGET_REQUIRED_COLUMNS,
        "Budget vs Actual",
    )

    for column in [
        "Budget",
        "Actual",
        "Prior Month",
        "Prior Year",
    ]:
        converted = pd.to_numeric(df[column], errors="coerce")

        if converted.isna().any():
            raise ValueError(
                f"Invalid numeric values found in {column}"
            )


def validate_transactions(df: pd.DataFrame) -> None:
    validate_columns(
        df,
        TRANSACTION_REQUIRED_COLUMNS,
        "GL Transactions",
    )

    duplicate_journals = df["Journal ID"].duplicated()

    if duplicate_journals.any():
        print(
            "Warning: duplicate Journal IDs found:",
            df.loc[duplicate_journals, "Journal ID"].tolist(),
        )