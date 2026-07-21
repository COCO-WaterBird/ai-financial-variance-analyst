"""
Unit tests for variance_calculator module.

Tests verify that all variance calculations are deterministic
and correctly separated from LLM generation.
"""

import pytest
import pandas as pd
import numpy as np
from src.variance_calculator import (
    VarianceDirection,
    VarianceRecord,
    FootingResult,
    RollingResult,
    CalculationReport,
    format_currency,
    safe_divide,
    determine_variance_direction,
    calculate_variance_record,
    check_footing,
    check_rolling_totals,
    calculate_all_variances,
    get_llm_input,
)


class TestSafeDivide:
    """Test safe division."""

    def test_normal_division(self):
        assert safe_divide(10, 5) == 2.0

    def test_zero_denominator(self):
        assert safe_divide(10, 0) == 0.0
        assert safe_divide(10, 0, default=-1.0) == -1.0

    def test_nan_denominator(self):
        assert safe_divide(10, np.nan) == 0.0


class TestFormatCurrency:
    """Test currency formatting."""

    def test_positive_large(self):
        assert format_currency(266667) == "$267K"

    def test_negative_large(self):
        assert format_currency(-266667) == "-$267K"

    def test_positive_small(self):
        assert format_currency(500) == "$500"

    def test_negative_small(self):
        assert format_currency(-500) == "-$500"


class TestDetermineVarianceDirection:
    """Test variance direction logic."""

    def test_expense_favorable(self):
        # Lower expenses = favorable
        assert determine_variance_direction(-10000, "Expense") == VarianceDirection.FAVORABLE

    def test_expense_unfavorable(self):
        # Higher expenses = unfavorable
        assert determine_variance_direction(10000, "Expense") == VarianceDirection.UNFAORABLE

    def test_revenue_favorable(self):
        # Higher revenue = favorable
        assert determine_variance_direction(10000, "Revenue") == VarianceDirection.FAVORABLE

    def test_revenue_unfavorable(self):
        # Lower revenue = unfavorable
        assert determine_variance_direction(-10000, "Revenue") == VarianceDirection.UNFAORABLE

    def test_neutral(self):
        assert determine_variance_direction(0, "Expense") == VarianceDirection.NEUTRAL

    def test_review_for_unknown_type(self):
        assert determine_variance_direction(1000, "Unknown") == VarianceDirection.REVIEW


class TestCalculateVarianceRecord:
    """Test single variance record calculation."""

    def test_basic_variance(self):
        """Test basic variance calculation."""
        row = pd.Series({
            "Account": "Test Account",
            "Cost Center": "CC1",
            "Month": "2026-01",
            "Budget": 1000000,
            "Actual": 1100000,
            "Prior Month Actual": 1050000,
            "Prior Year Actual": 1000000,
        })

        record = calculate_variance_record(row)

        assert record.budget == 1000000
        assert record.actual == 1100000
        assert record.variance_amount == 100000
        assert abs(record.variance_pct - 0.10) < 0.001
        assert record.variance_direction == VarianceDirection.UNFAORABLE

    def test_material_detection(self):
        """Test materiality detection."""
        row = pd.Series({
            "Account": "Large Account",
            "Budget": 1000000,
            "Actual": 1100000,  # 10% variance, >$50K -> material
            "Prior Month Actual": 1050000,
            "Prior Year Actual": 1000000,
        })

        record = calculate_variance_record(row, material_threshold=(50000, 0.05))
        assert record.is_material is True

        # Not material if below threshold
        row2 = pd.Series({
            "Account": "Small Account",
            "Budget": 1000000,
            "Actual": 1020000,  # 2% variance, <$50K -> not material
            "Prior Month Actual": 1000000,
            "Prior Year Actual": 1000000,
        })
        record2 = calculate_variance_record(row2, material_threshold=(50000, 0.05))
        assert record2.is_material is False

    def test_mom_anomaly(self):
        """Test MoM anomaly detection."""
        row = pd.Series({
            "Account": "Volatile Account",
            "Budget": 1000000,
            "Actual": 1100000,
            "Prior Month Actual": 850000,  # 29% MoM change
            "Prior Year Actual": 1000000,
        })

        record = calculate_variance_record(row, mom_threshold=0.20)
        assert record.is_mom_anomaly is True

    def test_yoy_anomaly(self):
        """Test YoY anomaly detection."""
        row = pd.Series({
            "Account": "Growing Account",
            "Budget": 1000000,
            "Actual": 1200000,
            "Prior Month Actual": 1150000,
            "Prior Year Actual": 1000000,  # 20% YoY change
        })

        record = calculate_variance_record(row, yoy_threshold=0.20)
        assert record.is_yoy_anomaly is True

    def test_zero_budget(self):
        """Test zero budget detection."""
        row = pd.Series({
            "Account": "New Account",
            "Budget": 0,
            "Actual": 50000,
            "Prior Month Actual": 0,
            "Prior Year Actual": 0,
        })

        record = calculate_variance_record(row)
        assert record.is_zero_budget is True
        assert "Actual activity with zero budget" in record.anomaly_reasons

    def test_formatted_output(self):
        """Test formatted values are computed."""
        row = pd.Series({
            "Account": "Test",
            "Budget": 1000000,
            "Actual": 1100000,
            "Prior Month Actual": 1050000,
            "Prior Year Actual": 1000000,
        })

        record = calculate_variance_record(row)

        assert "$100K" in record.variance_amount_fmt
        assert "10.0%" in record.variance_pct_fmt
        assert "+" in record.mom_fmt


class TestCheckFooting:
    """Test footing check."""

    def test_balanced_accounts(self):
        """Test balanced debit/credit accounts."""
        df = pd.DataFrame({
            "Debit": [100, 200],
            "Credit": [100, 200],
        })

        result = check_footing(df)
        assert result.is_balanced == True
        assert result.total_debit == 300
        assert result.total_credit == 300

    def test_imbalanced_accounts(self):
        """Test imbalanced accounts."""
        df = pd.DataFrame({
            "Debit": [100, 200],
            "Credit": [100, 150],  # 50 difference
        })

        result = check_footing(df)
        assert result.is_balanced == False
        assert result.imbalance == 50

    def test_fallback_to_budget_actual(self):
        """Test fallback to Budget/Actual when Debit/Credit not present."""
        df = pd.DataFrame({
            "Budget": [100, 200],
            "Actual": [100, 200],
        })

        result = check_footing(df)
        assert result.is_balanced == True


class TestCheckRollingTotals:
    """Test rolling totals check."""

    def test_consistent_totals(self):
        """Test consistent period totals."""
        df = pd.DataFrame({
            "Month": ["2026-01", "2026-02", "2026-03"],
            "Actual": [100, 100, 100],
        })

        result = check_rolling_totals(df)
        assert result is not None
        assert result.is_consistent == True

    def test_no_period_column(self):
        """Test handling when period column is missing."""
        df = pd.DataFrame({
            "Actual": [100, 200, 300],
        })

        result = check_rolling_totals(df)
        assert result is None


class TestCalculateAllVariances:
    """Test batch variance calculation."""

    def test_multiple_records(self):
        """Test calculating variances for multiple records."""
        df = pd.DataFrame([
            {
                "Account": "Account A",
                "Cost Center": "CC1",
                "Month": "2026-01",
                "Budget": 1000000,
                "Actual": 1100000,
                "Prior Month Actual": 1000000,
                "Prior Year Actual": 1000000,
            },
            {
                "Account": "Account B",
                "Cost Center": "CC1",
                "Month": "2026-01",
                "Budget": 500000,
                "Actual": 500000,  # No variance
                "Prior Month Actual": 500000,
                "Prior Year Actual": 500000,
            },
        ])

        report = calculate_all_variances(df)

        assert report.total_accounts == 2
        assert len(report.records) == 2
        assert report.material_count == 1  # Account A is material

    def test_calculation_report(self):
        """Test CalculationReport structure."""
        df = pd.DataFrame([
            {
                "Account": "Material Account",
                "Budget": 1000000,
                "Actual": 1100000,
                "Prior Month Actual": 1000000,
                "Prior Year Actual": 1000000,
            },
        ])

        report = calculate_all_variances(df)

        assert isinstance(report, CalculationReport)
        assert report.footing is not None
        assert isinstance(report.summary_df, pd.DataFrame)
        assert len(report.summary_df) == 1

    def test_verification(self):
        """Test report verification."""
        df = pd.DataFrame([
            {
                "Account": "Test",
                "Budget": 1000000,
                "Actual": 1100000,
                "Prior Month Actual": 1000000,
                "Prior Year Actual": 1000000,
            },
        ])

        report = calculate_all_variances(df)
        is_valid, errors = report.verify()

        assert is_valid is True
        assert len(errors) == 0


class TestGetLLMInput:
    """Test LLM input generation."""

    def test_llm_input_structure(self):
        """Test that LLM input has correct structure."""
        df = pd.DataFrame([
            {
                "Account": "Material Account",
                "Budget": 1000000,
                "Actual": 1100000,
                "Prior Month Actual": 1000000,
                "Prior Year Actual": 1000000,
            },
            {
                "Account": "Normal Account",
                "Budget": 500000,
                "Actual": 510000,
                "Prior Month Actual": 500000,
                "Prior Year Actual": 500000,
            },
        ])

        report = calculate_all_variances(df)
        llm_input = get_llm_input(report)

        assert "calculation_summary" in llm_input
        assert "variance_records" in llm_input
        assert "directive" in llm_input
        assert llm_input["calculation_summary"]["total_accounts"] == 2

    def test_directive_present(self):
        """Test that safety directive is included."""
        df = pd.DataFrame([
            {
                "Account": "Test",
                "Budget": 1000000,
                "Actual": 1100000,
                "Prior Month Actual": 1000000,
                "Prior Year Actual": 1000000,
            },
        ])

        report = calculate_all_variances(df)
        llm_input = get_llm_input(report)

        assert "Do NOT recalculate" in llm_input["directive"]
        assert "pre-computed values" in llm_input["directive"]


class TestIntegration:
    """Integration tests with real scenarios."""

    def test_full_workflow(self):
        """Test complete variance calculation workflow."""
        # Create realistic data
        df = pd.DataFrame([
            {
                "Account": "Manufacturing Materials - Battery Components",
                "Cost Center": "Production",
                "Month": "2026-01",
                "Budget": 800000,
                "Actual": 967000,
                "Prior Month Actual": 920000,
                "Prior Year Actual": 850000,
            },
            {
                "Account": "Direct Labor - Assembly",
                "Cost Center": "Production",
                "Month": "2026-01",
                "Budget": 400000,
                "Actual": 420000,
                "Prior Month Actual": 400000,
                "Prior Year Actual": 390000,
            },
            {
                "Account": "Utilities - Plant",
                "Cost Center": "Facilities",
                "Month": "2026-01",
                "Budget": 100000,
                "Actual": 115000,
                "Prior Month Actual": 95000,
                "Prior Year Actual": 100000,
            },
            {
                "Account": "Office Supplies",
                "Cost Center": "Admin",
                "Month": "2026-01",
                "Budget": 50000,
                "Actual": 51000,
                "Prior Month Actual": 50000,
                "Prior Year Actual": 50000,
            },
        ])

        # Calculate
        report = calculate_all_variances(df)

        # Verify summary
        assert report.total_accounts == 4
        assert report.material_count >= 1  # Materials should be material

        # Verify footing check
        assert report.footing is not None

        # Get LLM input
        llm_input = get_llm_input(report)
        assert len(llm_input["variance_records"]) > 0

        # Print summary for verification
        print(f"\n=== Variance Calculation Report ===")
        print(f"Total accounts: {report.total_accounts}")
        print(f"Material: {report.material_count}")
        print(f"Anomalies: {report.anomaly_count}")
        print(f"Footing: {report.footing.message}")
        print(f"\nRecords needing explanation:")
        for record in llm_input["variance_records"]:
            print(f"  - {record['account']}: {record['variance_amount_fmt']} ({record['variance_pct_fmt']})")
            print(f"    Reasons: {record['anomaly_reasons']}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
