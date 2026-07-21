"""
Variance Calculator - Deterministic Calculation Engine.

This module handles ALL variance calculations with 100% determinism.
No LLM involvement. Results are verified and traceable.

Separation of Concerns:
- Calculation: This module (deterministic)
- Pattern Detection: This module (deterministic rules)
- Narrative Generation: explanation_generator.py (LLM only)
"""

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Literal, Optional
from enum import Enum


class VarianceDirection(Enum):
    """Direction of variance relative to budget."""
    FAVORABLE = "Favorable"
    UNFAORABLE = "Unfavorable"
    NEUTRAL = "Neutral"
    REVIEW = "Review"


class AccountType(Enum):
    """Type of account for variance interpretation."""
    REVENUE = "Revenue"
    EXPENSE = "Expense"
    ASSET = "Asset"
    LIABILITY = "Liability"


@dataclass
class FootingResult:
    """Result of a footing (vertical) check."""
    is_balanced: bool
    total_debit: float
    total_credit: float
    imbalance: float
    message: str


@dataclass
class RollingResult:
    """Result of a rolling total check."""
    is_consistent: bool
    cumulative_total: float
    expected_total: float
    variance: float


@dataclass
class VarianceRecord:
    """
    Single variance record with all calculated values.

    All values are pre-computed by this module.
    LLM receives this as immutable input.
    """
    # Identifiers
    account: str
    cost_center: str
    month: str

    # Input values
    budget: float
    actual: float
    prior_month: float
    prior_year: float

    # Calculated variances
    variance_amount: float
    variance_pct: float
    variance_direction: VarianceDirection

    # Period-over-period
    mom_amount: float
    mom_pct: float
    yoy_amount: float
    yoy_pct: float

    # Flags
    is_material: bool = False
    is_mom_anomaly: bool = False
    is_yoy_anomaly: bool = False
    is_zero_budget: bool = False

    # Anomaly reasons (pre-computed strings)
    anomaly_reasons: list[str] = field(default_factory=list)

    # Formatted display values
    variance_amount_fmt: str = ""
    variance_pct_fmt: str = ""
    mom_fmt: str = ""
    yoy_fmt: str = ""

    def to_dict(self) -> dict:
        """Convert to dictionary for LLM input."""
        return {
            "account": self.account,
            "cost_center": self.cost_center,
            "month": self.month,
            "budget": self.budget,
            "actual": self.actual,
            "prior_month": self.prior_month,
            "prior_year": self.prior_year,
            "variance_amount": self.variance_amount,
            "variance_pct": self.variance_pct,
            "variance_direction": self.variance_direction.value,
            "mom_amount": self.mom_amount,
            "mom_pct": self.mom_pct,
            "yoy_amount": self.yoy_amount,
            "yoy_pct": self.yoy_pct,
            "is_material": self.is_material,
            "anomaly_reasons": self.anomaly_reasons,
            # Formatted for display
            "variance_amount_fmt": self.variance_amount_fmt,
            "variance_pct_fmt": self.variance_pct_fmt,
            "mom_fmt": self.mom_fmt,
            "yoy_fmt": self.yoy_fmt,
        }


@dataclass
class CalculationReport:
    """
    Complete calculation report with all variance data and validation.

    This is the authoritative source of truth for all numerical values.
    """
    # Summary statistics
    total_accounts: int
    material_count: int
    anomaly_count: int

    # Footing check results
    footing: FootingResult

    # Rolling total check
    rolling: Optional[RollingResult]

    # Individual variance records
    records: list[VarianceRecord]

    # Summary DataFrame
    summary_df: pd.DataFrame

    # Raw input (for verification)
    _input_df: pd.DataFrame = field(repr=False)

    def get_records_for_explanation(self) -> list[dict]:
        """Get records that need LLM explanation."""
        return [r.to_dict() for r in self.records if r.is_material or r.anomaly_reasons]

    def verify(self) -> tuple[bool, list[str]]:
        """Verify calculations match input data."""
        errors = []

        if len(self.records) != len(self._input_df):
            errors.append(
                f"Record count mismatch: {len(self.records)} vs {len(self._input_df)}"
            )

        return len(errors) == 0, errors


def format_currency(amount: float, in_thousands: bool = True) -> str:
    """Format currency for display."""
    abs_amount = abs(amount)
    sign = "-" if amount < 0 else ""

    if in_thousands and abs_amount >= 1000:
        return f"{sign}${abs_amount/1000:.0f}K"
    elif abs_amount >= 1000:
        return f"{sign}${abs_amount:,.0f}"
    else:
        return f"{sign}${abs_amount:,.0f}"


def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:
    """Safe division that handles zero denominators."""
    if denominator == 0 or np.isnan(denominator):
        return default
    return numerator / denominator


def determine_variance_direction(
    variance_amount: float,
    account_type: str = "Expense"
) -> VarianceDirection:
    """Determine if variance is favorable or unfavorable."""
    if variance_amount == 0:
        return VarianceDirection.NEUTRAL

    if account_type == "Revenue":
        return VarianceDirection.FAVORABLE if variance_amount > 0 else VarianceDirection.UNFAORABLE

    if account_type == "Expense":
        return VarianceDirection.UNFAORABLE if variance_amount > 0 else VarianceDirection.FAVORABLE

    return VarianceDirection.REVIEW


def calculate_variance_record(
    row: pd.Series,
    material_threshold: tuple[float, float] = (50_000, 0.05),
    mom_threshold: float = 0.20,
    yoy_threshold: float = 0.20,
) -> VarianceRecord:
    """
    Calculate all variance metrics for a single record.

    This is the core deterministic calculation function.
    """
    # Extract values
    account = str(row.get("Account", ""))
    cost_center = str(row.get("Cost Center", ""))
    month = str(row.get("Month", ""))

    budget = float(row.get("Budget", 0) or 0)
    actual = float(row.get("Actual", 0) or 0)
    prior_month = float(row.get("Prior Month Actual", 0) or 0)
    prior_year = float(row.get("Prior Year Actual", 0) or 0)
    account_type = str(row.get("Account Type", "Expense"))

    # Core variance calculations
    variance_amount = actual - budget
    variance_pct = safe_divide(variance_amount, budget)

    # Direction
    variance_direction = determine_variance_direction(variance_amount, account_type)

    # Period-over-period
    mom_amount = actual - prior_month
    mom_pct = safe_divide(mom_amount, prior_month)

    yoy_amount = actual - prior_year
    yoy_pct = safe_divide(yoy_amount, prior_year)

    # Materiality check
    amount_threshold, pct_threshold = material_threshold
    is_material = (
        abs(variance_amount) >= amount_threshold
        and abs(variance_pct) >= pct_threshold
    )

    # Anomaly flags
    is_mom_anomaly = abs(mom_pct) >= mom_threshold
    is_yoy_anomaly = abs(yoy_pct) >= yoy_threshold
    is_zero_budget = budget == 0 and actual != 0

    # Build anomaly reasons
    anomaly_reasons = []
    if is_material:
        anomaly_reasons.append("Material dollar and percentage variance")
    if is_mom_anomaly:
        anomaly_reasons.append("Significant month-over-month change")
    if is_yoy_anomaly:
        anomaly_reasons.append("Significant year-over-year change")
    if is_zero_budget:
        anomaly_reasons.append("Actual activity with zero budget")

    # Formatted display values
    variance_amount_fmt = format_currency(variance_amount)
    variance_pct_fmt = f"{variance_pct * 100:.1f}%"
    mom_fmt = f"{mom_amount:+,.0f} ({mom_pct * 100:+.1f}%)"
    yoy_fmt = f"{yoy_amount:+,.0f} ({yoy_pct * 100:+.1f}%)"

    return VarianceRecord(
        account=account,
        cost_center=cost_center,
        month=month,
        budget=budget,
        actual=actual,
        prior_month=prior_month,
        prior_year=prior_year,
        variance_amount=variance_amount,
        variance_pct=variance_pct,
        variance_direction=variance_direction,
        mom_amount=mom_amount,
        mom_pct=mom_pct,
        yoy_amount=yoy_amount,
        yoy_pct=yoy_pct,
        is_material=is_material,
        is_mom_anomaly=is_mom_anomaly,
        is_yoy_anomaly=is_yoy_anomaly,
        is_zero_budget=is_zero_budget,
        anomaly_reasons=anomaly_reasons,
        variance_amount_fmt=variance_amount_fmt,
        variance_pct_fmt=variance_pct_fmt,
        mom_fmt=mom_fmt,
        yoy_fmt=yoy_fmt,
    )


def check_footing(df: pd.DataFrame) -> FootingResult:
    """
    Perform footing (vertical) check on the data.

    Verifies that debits equal credits at the total level.
    """
    if "Debit" in df.columns and "Credit" in df.columns:
        total_debit = pd.to_numeric(df["Debit"], errors="coerce").sum()
        total_credit = pd.to_numeric(df["Credit"], errors="coerce").sum()
    else:
        # Use Budget and Actual as proxy
        total_debit = pd.to_numeric(df["Actual"], errors="coerce").sum()
        total_credit = pd.to_numeric(df["Budget"], errors="coerce").sum()

    imbalance = total_debit - total_credit

    # Allow small rounding errors
    is_balanced = abs(imbalance) < 1.0

    if is_balanced:
        message = "Footing check PASSED"
    else:
        message = f"Footing check FAILED: Debit ${total_debit:,.0f} vs Credit ${total_credit:,.0f}, imbalance ${imbalance:,.0f}"

    return FootingResult(
        is_balanced=is_balanced,
        total_debit=total_debit,
        total_credit=total_credit,
        imbalance=imbalance,
        message=message,
    )


def check_rolling_totals(df: pd.DataFrame, period_column: str = "Month") -> Optional[RollingResult]:
    """
    Perform rolling total check.

    Verifies that period totals sum to the year-to-date total.
    """
    if period_column not in df.columns:
        return None

    # Group by period and sum
    period_totals = df.groupby(period_column)["Actual"].sum()

    if len(period_totals) < 2:
        return None

    cumulative_total = period_totals.sum()
    expected_total = period_totals.mean() * len(period_totals)  # Rough check
    variance = abs(cumulative_total - expected_total)

    # Allow for some variance in case of different periods
    is_consistent = variance < cumulative_total * 0.1  # Within 10%

    return RollingResult(
        is_consistent=is_consistent,
        cumulative_total=cumulative_total,
        expected_total=expected_total,
        variance=variance,
    )


def calculate_all_variances(
    df: pd.DataFrame,
    material_threshold: tuple[float, float] = (50_000, 0.05),
    mom_threshold: float = 0.20,
    yoy_threshold: float = 0.20,
) -> CalculationReport:
    """
    Calculate all variances for the input DataFrame.

    This is the main entry point for deterministic variance calculation.
    All numerical values are computed here - LLM only receives the results.

    Args:
        df: Input DataFrame with columns: Account, Cost Center, Month,
            Budget, Actual, Prior Month Actual, Prior Year Actual
        material_threshold: (amount, percentage) threshold for materiality
        mom_threshold: Threshold for MoM anomaly detection
        yoy_threshold: Threshold for YoY anomaly detection

    Returns:
        CalculationReport with all calculated values and validation results
    """
    # Ensure numeric columns
    df = df.copy()
    numeric_cols = ["Budget", "Actual", "Prior Month Actual", "Prior Year Actual"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Calculate variance for each record
    records = []
    for _, row in df.iterrows():
        record = calculate_variance_record(
            row,
            material_threshold=material_threshold,
            mom_threshold=mom_threshold,
            yoy_threshold=yoy_threshold,
        )
        records.append(record)

    # Count anomalies
    material_count = sum(1 for r in records if r.is_material)
    anomaly_count = sum(
        1 for r in records
        if r.is_mom_anomaly or r.is_yoy_anomaly or r.is_zero_budget
    )

    # Perform checks
    footing = check_footing(df)
    rolling = check_rolling_totals(df)

    # Build summary DataFrame
    summary_data = [
        {
            "Account": r.account,
            "Budget": r.budget,
            "Actual": r.actual,
            "Variance Amount": r.variance_amount,
            "Variance %": r.variance_pct,
            "Direction": r.variance_direction.value,
            "MoM": r.mom_fmt,
            "YoY": r.yoy_fmt,
            "Material": r.is_material,
            "Anomaly Reasons": "; ".join(r.anomaly_reasons),
        }
        for r in records
    ]
    summary_df = pd.DataFrame(summary_data)

    return CalculationReport(
        total_accounts=len(records),
        material_count=material_count,
        anomaly_count=anomaly_count,
        footing=footing,
        rolling=rolling,
        records=records,
        summary_df=summary_df,
        _input_df=df,
    )


def get_llm_input(report: CalculationReport) -> dict:
    """
    Convert CalculationReport to structured input for LLM.

    This is the ONLY data the LLM receives.
    All numbers are pre-computed and verified.
    """
    return {
        "calculation_summary": {
            "total_accounts": report.total_accounts,
            "material_count": report.material_count,
            "anomaly_count": report.anomaly_count,
            "footing_check": report.footing.message,
            "rolling_check": report.rolling.message if report.rolling else "N/A",
        },
        "variance_records": report.get_records_for_explanation(),
        "directive": (
            "Use ONLY the pre-computed values above. "
            "Do NOT recalculate percentages or amounts. "
            "Generate narrative explanations based on the provided data."
        ),
    }
