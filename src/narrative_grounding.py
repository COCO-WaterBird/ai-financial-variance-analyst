"""
NarrativeGrounding: Deterministic calculation engine for variance narratives.

All numerical values used in AI-generated narratives MUST come from this module.
LLM is only responsible for language generation and pattern description.

Design principle: Numbers are computed once, validated, then passed to LLM as immutable facts.
"""

import pandas as pd
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TransactionSummary:
    """Pre-computed transaction statistics."""
    total_amount: float        # Sum of all GL transactions (actual expense evidence)
    total_fmt: str
    count: int
    top_vendors: list[dict]  # [{"vendor": str, "amount": float, "pct": float}, ...]
    avg_amount: float
    std_amount: float
    min_amount: float
    max_amount: float


@dataclass
class VarianceMetrics:
    """Pre-computed variance metrics - source of truth for all narrative numbers."""
    # Core metrics (must match variance_df columns)
    budget: float
    actual: float
    variance_amount: float  # actual - budget
    variance_pct: float     # variance / budget * 100

    # Month-over-month
    prior_month: float
    mom_change: float       # actual - prior_month
    mom_pct: float          # mom_change / prior_month * 100

    # Year-over-year
    prior_year: float
    yoy_change: float       # actual - prior_year
    yoy_pct: float           # yoy_change / prior_year * 100

    # Formatted strings for display
    variance_amount_fmt: str  # "$115K" or "$115,481"
    variance_pct_fmt: str     # "52.7%"
    mom_change_fmt: str
    mom_pct_fmt: str
    yoy_change_fmt: str
    yoy_pct_fmt: str

    # Descriptive flags (computed deterministically)
    is_materials: bool
    is_labor: bool
    is_recurring: bool       # Based on YoY comparison
    is_seasonal: bool        # Based on MoM volatility


@dataclass
class TransactionAnalysis:
    """Pre-computed transaction analysis results."""
    summaries: list[TransactionSummary]
    top_transactions: list[dict]  # Top N by amount
    top_vendors: list[dict]      # Top vendors with amounts and percentages
    variance_explained_pct: float  # % of variance explained by top transactions
    anomaly_count: int
    anomaly_descriptions: list[str]


@dataclass
class NarrativeGrounding:
    """
    Complete deterministic data package for narrative generation.

    This object contains ALL numerical facts that will appear in the narrative.
    LLM receives this as immutable input and MUST NOT recalculate or invent numbers.
    """
    metrics: VarianceMetrics
    transaction_analysis: TransactionAnalysis
    context_flags: list[str]  # e.g., ["Material cost increase", "Volume decrease"]

    # Verification checksum for QA
    _input_record: dict = field(repr=False)

    def verify(self) -> tuple[bool, list[str]]:
        """
        Verify that all computed values match the input record.
        Returns (is_valid, error_messages).

        Note: Only verifies fields that exist in the input record.
        Variance Amount is computed from Budget/Actual, not verified against input.
        """
        errors = []
        record = self._input_record

        # Core metrics - verify only if fields exist in input
        budget_input = record.get("Budget")
        if budget_input is not None and abs(self.metrics.budget - float(budget_input)) > 0.01:
            errors.append(f"Budget mismatch: computed={self.metrics.budget}, input={budget_input}")

        actual_input = record.get("Actual")
        if actual_input is not None and abs(self.metrics.actual - float(actual_input)) > 0.01:
            errors.append(f"Actual mismatch: computed={self.metrics.actual}, input={actual_input}")

        return len(errors) == 0, errors


def compute_variance_metrics(record: dict) -> VarianceMetrics:
    """
    Compute all variance metrics from a single record (row from variance_df).

    All calculations are deterministic - no LLM involvement.
    """
    budget = float(record.get("Budget", 0) or 0)
    actual = float(record.get("Actual", 0) or 0)
    prior_month = float(record.get("Prior Month Actual", record.get("Prior Month", 0)) or 0)
    prior_year = float(record.get("Prior Year Actual", record.get("Prior Year", 0)) or 0)

    # Core variance
    variance_amount = actual - budget
    variance_pct = (variance_amount / budget * 100) if budget != 0 else 0.0

    # MoM
    mom_change = actual - prior_month
    mom_pct = (mom_change / prior_month * 100) if prior_month != 0 else 0.0

    # YoY
    yoy_change = actual - prior_year
    yoy_pct = (yoy_change / prior_year * 100) if prior_year != 0 else 0.0

    # Formatted strings
    variance_amount_fmt = _format_currency(variance_amount)
    variance_pct_fmt = f"{variance_pct:.1f}%"
    mom_change_fmt = _format_currency(mom_change)
    mom_pct_fmt = f"{mom_pct:.1f}%"
    yoy_change_fmt = _format_currency(yoy_change)
    yoy_pct_fmt = f"{yoy_pct:.1f}%"

    # Classification flags (deterministic)
    account_name = str(record.get("Account Name", "")).lower()
    is_materials = any(kw in account_name for kw in ["material", "raw", "component", "parts"])
    is_labor = any(kw in account_name for kw in ["labor", "wage", "salary", "headcount", "personnel"])

    # Recurring: YoY variance is significant and in same direction
    is_recurring = abs(yoy_pct) > 10 and (yoy_change != 0)

    # Seasonal: MoM volatility is high
    is_seasonal = abs(mom_pct) > 30 if mom_pct != 0 else False

    return VarianceMetrics(
        budget=budget,
        actual=actual,
        variance_amount=variance_amount,
        variance_pct=variance_pct,
        prior_month=prior_month,
        mom_change=mom_change,
        mom_pct=mom_pct,
        prior_year=prior_year,
        yoy_change=yoy_change,
        yoy_pct=yoy_pct,
        variance_amount_fmt=variance_amount_fmt,
        variance_pct_fmt=variance_pct_fmt,
        mom_change_fmt=mom_change_fmt,
        mom_pct_fmt=mom_pct_fmt,
        yoy_change_fmt=yoy_change_fmt,
        yoy_pct_fmt=yoy_pct_fmt,
        is_materials=is_materials,
        is_labor=is_labor,
        is_recurring=is_recurring,
        is_seasonal=is_seasonal,
    )


def _format_currency(amount: float, in_thousands: bool = True) -> str:
    """Format currency - deterministic, no LLM involvement."""
    abs_amount = abs(amount)
    sign = "-" if amount < 0 else ""

    if in_thousands and abs_amount >= 1000:
        return f"{sign}${abs_amount/1000:.0f}K"
    elif abs_amount >= 1000:
        return f"{sign}${abs_amount:,.0f}"
    else:
        return f"{sign}${abs_amount:,.0f}"


def compute_transaction_analysis(
    transactions: pd.DataFrame,
    variance_amount: float
) -> TransactionAnalysis:
    """
    Analyze supporting transactions - deterministic computation.

    Returns pre-computed statistics that LLM will reference.
    """
    if transactions is None or transactions.empty:
        return TransactionAnalysis(
            summaries=[],
            top_transactions=[],
            top_vendors=[],
            variance_explained_pct=0.0,
            anomaly_count=0,
            anomaly_descriptions=[],
        )

    # Ensure numeric
    if "Amount" in transactions.columns:
        transactions = transactions.copy()
        transactions["Amount"] = pd.to_numeric(transactions["Amount"], errors="coerce").fillna(0)

    # Sort by absolute amount descending
    transactions = transactions.copy()
    transactions["Abs_Amount"] = transactions["Amount"].abs()
    transactions = transactions.sort_values("Abs_Amount", ascending=False)

    # Top transactions
    top_tx = transactions.head(10).to_dict("records")
    for tx in top_tx:
        tx.pop("Abs_Amount", None)

    # Top vendors
    vendor_col = None
    for col in ["Vendor", "Vendor Name", "Supplier"]:
        if col in transactions.columns:
            vendor_col = col
            break

    top_vendors = []
    if vendor_col:
        vendor_summary = transactions.groupby(vendor_col)["Amount"].sum().sort_values(ascending=False).head(5)
        total_amount = transactions["Amount"].sum()
        for vendor, amount in vendor_summary.items():
            pct = (amount / total_amount * 100) if total_amount != 0 else 0
            top_vendors.append({
                "vendor": str(vendor),
                "amount": float(amount),
                "amount_fmt": _format_currency(float(amount)),
                "pct": float(pct),
            })

    # Variance explained: how much of the variance does the transaction evidence cover?
    # Denominator is abs(variance_amount), NOT transaction total
    abs_var = abs(variance_amount)
    if abs_var > 0:
        explained = sum(abs(t.get("amount", 0)) for t in top_tx)
        variance_explained_pct = min((explained / abs_var) * 100, 100.0)
    else:
        variance_explained_pct = 0.0

    # Basic anomaly detection (deterministic rules)
    anomaly_descriptions = []
    anomaly_count = 0

    if len(transactions) > 0:
        # High value outlier
        q75 = transactions["Amount"].quantile(0.75)
        q25 = transactions["Amount"].quantile(0.25)
        iqr = q75 - q25
        upper_bound = q75 + 3 * iqr

        outliers = transactions[transactions["Amount"] > upper_bound]
        if len(outliers) > 0:
            anomaly_count += len(outliers)
            anomaly_descriptions.append(f"{len(outliers)} high-value outliers detected (>3x IQR from Q75)")

        # Unusual count
        if len(transactions) > 50:
            anomaly_count += 1
            anomaly_descriptions.append(f"High transaction count ({len(transactions)} items) - may indicate timing issues")

    return TransactionAnalysis(
        summaries=[],  # Simplified for now
        top_transactions=top_tx,
        top_vendors=top_vendors,
        variance_explained_pct=variance_explained_pct,
        anomaly_count=anomaly_count,
        anomaly_descriptions=anomaly_descriptions,
    )


def build_narrative_grounding(
    variance_record: dict,
    supporting_transactions: list[dict],
) -> NarrativeGrounding:
    """
    Build complete grounding package for narrative generation.

    This is the ONLY source of numerical facts for the LLM.
    All values are computed deterministically and verified.
    """
    # Compute metrics
    metrics = compute_variance_metrics(variance_record)

    # Compute transaction analysis
    tx_df = pd.DataFrame(supporting_transactions) if supporting_transactions else pd.DataFrame()
    tx_analysis = compute_transaction_analysis(tx_df, metrics.variance_amount)

    # Build context flags
    context_flags = []
    if metrics.is_materials:
        context_flags.append("Material cost category")
    if metrics.is_labor:
        context_flags.append("Labor cost category")
    if metrics.is_recurring:
        context_flags.append("Recurring variance pattern (YoY significant)")
    if metrics.is_seasonal:
        context_flags.append("High month-over-month volatility")
    if tx_analysis.anomaly_count > 0:
        context_flags.append(f"Transaction anomalies detected ({tx_analysis.anomaly_count})")

    grounding = NarrativeGrounding(
        metrics=metrics,
        transaction_analysis=tx_analysis,
        context_flags=context_flags,
        _input_record=variance_record,
    )

    # Verify
    is_valid, errors = grounding.verify()
    if not is_valid:
        raise ValueError(f"Grounding verification failed: {errors}")

    return grounding


def grounding_to_llm_input(grounding: NarrativeGrounding) -> dict:
    """
    Convert grounding to structured input for LLM.

    The LLM receives ONLY pre-computed, verified values.
    It is instructed NOT to calculate its own numbers.
    """
    return {
        "pre_computed_metrics": {
            "budget": grounding.metrics.budget,
            "actual": grounding.metrics.actual,
            "variance_amount": grounding.metrics.variance_amount,
            "variance_amount_formatted": grounding.metrics.variance_amount_fmt,
            "variance_pct": grounding.metrics.variance_pct,
            "variance_pct_formatted": grounding.metrics.variance_pct_fmt,
            "prior_month": grounding.metrics.prior_month,
            "mom_change": grounding.metrics.mom_change,
            "mom_change_formatted": grounding.metrics.mom_change_fmt,
            "mom_pct_formatted": grounding.metrics.mom_pct_fmt,
            "prior_year": grounding.metrics.prior_year,
            "yoy_change": grounding.metrics.yoy_change,
            "yoy_change_formatted": grounding.metrics.yoy_change_fmt,
            "yoy_pct_formatted": grounding.metrics.yoy_pct_fmt,
        },
        "transaction_analysis": {
            "top_transactions": grounding.transaction_analysis.top_transactions,
            "top_vendors": grounding.transaction_analysis.top_vendors,
            "variance_explained_pct": grounding.transaction_analysis.variance_explained_pct,
            "anomaly_count": grounding.transaction_analysis.anomaly_count,
            "anomaly_descriptions": grounding.transaction_analysis.anomaly_descriptions,
        },
        "context_flags": grounding.context_flags,
        "directive": "Use ONLY the values from 'pre_computed_metrics' and 'transaction_analysis'. Do NOT calculate your own percentages or amounts.",
    }
