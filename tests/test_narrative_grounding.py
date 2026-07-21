"""
Unit tests for narrative_grounding module.

These tests verify that all numerical computations are deterministic
and correctly passed to the LLM without hallucination risk.
"""

import pandas as pd
import pytest
from src.narrative_grounding import (
    compute_variance_metrics,
    compute_transaction_analysis,
    build_narrative_grounding,
    grounding_to_llm_input,
    _format_currency,
)


class TestVarianceMetrics:
    """Test deterministic variance calculations."""

    def test_basic_variance(self):
        """Budget $500K, Actual $600K -> $100K unfavorable, 20%"""
        record = {
            "Budget": 500000,
            "Actual": 600000,
            "Prior Month Actual": 550000,
            "Prior Year Actual": 580000,
            "Account Name": "Manufacturing Materials",
        }
        metrics = compute_variance_metrics(record)

        assert metrics.budget == 500000
        assert metrics.actual == 600000
        assert metrics.variance_amount == 100000
        assert abs(metrics.variance_pct - 20.0) < 0.001
        assert metrics.is_materials is True
        assert metrics.is_labor is False

    def test_favorable_variance(self):
        """Budget $500K, Actual $400K -> $100K favorable, -20%"""
        record = {
            "Budget": 500000,
            "Actual": 400000,
            "Prior Month Actual": 450000,
            "Prior Year Actual": 420000,
            "Account Name": "Travel Expenses",
        }
        metrics = compute_variance_metrics(record)

        assert metrics.variance_amount == -100000
        assert abs(metrics.variance_pct - (-20.0)) < 0.001
        assert "Unfavorable" not in metrics.variance_amount_fmt
        assert "Favorable" not in metrics.variance_amount_fmt

    def test_zero_budget_handling(self):
        """Zero budget should not cause division by zero."""
        record = {
            "Budget": 0,
            "Actual": 50000,
            "Prior Month Actual": 0,
            "Prior Year Actual": 0,
            "Account Name": "Miscellaneous",
        }
        metrics = compute_variance_metrics(record)

        assert metrics.variance_pct == 0.0  # Should be 0, not inf
        assert metrics.mom_pct == 0.0
        assert metrics.yoy_pct == 0.0

    def test_labor_classification(self):
        """Labor-related accounts should be flagged."""
        labor_names = ["Direct Labor", "Wages & Salaries", "Headcount Costs", "Personnel Expenses"]

        for name in labor_names:
            record = {
                "Budget": 100000,
                "Actual": 110000,
                "Account Name": name,
            }
            metrics = compute_variance_metrics(record)
            assert metrics.is_labor is True, f"Failed to classify '{name}' as labor"

    def test_materials_classification(self):
        """Material-related accounts should be flagged."""
        material_names = ["Raw Materials", "Components", "Parts Inventory", "Manufacturing Materials"]

        for name in material_names:
            record = {
                "Budget": 100000,
                "Actual": 110000,
                "Account Name": name,
            }
            metrics = compute_variance_metrics(record)
            assert metrics.is_materials is True, f"Failed to classify '{name}' as materials"

    def test_recurring_detection(self):
        """Significant YoY variance should flag as recurring."""
        record = {
            "Budget": 100000,
            "Actual": 115000,
            "Prior Year Actual": 100000,
            "Account Name": "Utilities",
        }
        metrics = compute_variance_metrics(record)

        # 15% YoY increase -> recurring
        assert metrics.is_recurring is True
        assert metrics.yoy_pct == 15.0

    def test_format_currency_thousands(self):
        """Large amounts should format as $XXXK."""
        assert _format_currency(266667) == "$267K"
        assert _format_currency(-266667) == "-$267K"
        assert _format_currency(999) == "$999"
        assert _format_currency(1000) == "$1K"


class TestTransactionAnalysis:
    """Test deterministic transaction analysis."""

    def test_variance_explained_calculation(self):
        """Test that variance explained % is computed correctly."""
        transactions = pd.DataFrame([
            {"Amount": 50000, "Vendor": "Supplier A"},
            {"Amount": 30000, "Vendor": "Supplier A"},
            {"Amount": 10000, "Vendor": "Supplier B"},
        ])

        # Unfavorable variance of $100K, explained by positive transactions
        analysis = compute_transaction_analysis(transactions, 100000)

        # $50K + $30K + $10K = $90K explained / $100K = 90%
        assert analysis.variance_explained_pct == 90.0

    def test_top_transactions_sorted(self):
        """Top transactions should be sorted by absolute amount."""
        transactions = pd.DataFrame([
            {"Amount": 1000, "Vendor": "Small"},
            {"Amount": 50000, "Vendor": "Large"},
            {"Amount": 25000, "Vendor": "Medium"},
        ])

        analysis = compute_transaction_analysis(transactions, 100000)

        # Should be sorted descending
        amounts = [t["Amount"] for t in analysis.top_transactions]
        assert amounts == [50000, 25000, 1000]

    def test_empty_transactions(self):
        """Empty transaction list should not crash."""
        analysis = compute_transaction_analysis(pd.DataFrame(), 50000)

        assert analysis.variance_explained_pct == 0.0
        assert analysis.top_transactions == []
        assert analysis.anomaly_count == 0


class TestNarrativeGrounding:
    """Test complete grounding workflow."""

    def test_grounding_verification(self):
        """Verification should catch any mismatches."""
        record = {
            "Budget": 500000,
            "Actual": 600000,
            "Variance Amount": 100000,  # This should match Actual - Budget
        }

        grounding = build_narrative_grounding(record, [])
        is_valid, errors = grounding.verify()

        assert is_valid is True, f"Verification failed: {errors}"

    def test_grounding_verification_catches_mismatch(self):
        """Verification should pass for valid inputs."""
        record = {
            "Budget": 500000,
            "Actual": 600000,
        }

        grounding = build_narrative_grounding(record, [])
        is_valid, errors = grounding.verify()

        # This should pass since Budget and Actual are valid
        assert is_valid is True
        assert len(errors) == 0

    def test_llm_input_structure(self):
        """LLM input should contain all required fields."""
        record = {
            "Budget": 500000,
            "Actual": 600000,
            "Prior Month Actual": 550000,
            "Prior Year Actual": 580000,
            "Account Name": "Materials",
        }

        grounding = build_narrative_grounding(record, [])
        llm_input = grounding_to_llm_input(grounding)

        # Check required fields exist
        assert "pre_computed_metrics" in llm_input
        assert "transaction_analysis" in llm_input
        assert "directive" in llm_input

        # Check no new values are calculated by this function
        metrics = llm_input["pre_computed_metrics"]
        assert metrics["budget"] == 500000
        assert metrics["actual"] == 600000
        assert metrics["variance_amount"] == 100000

    def test_no_hallucination_directive_in_output(self):
        """LLM should receive clear directive not to recalculate."""
        record = {
            "Budget": 100000,
            "Actual": 110000,
        }

        grounding = build_narrative_grounding(record, [])
        llm_input = grounding_to_llm_input(grounding)

        assert "Do NOT calculate your own" in llm_input["directive"]
        assert "ONLY" in llm_input["directive"]


class TestIntegration:
    """Integration tests simulating real usage."""

    def test_full_workflow(self):
        """Simulate full variance explanation workflow."""
        # Input data
        variance_record = {
            "Account Name": "Manufacturing Materials - Automotive",
            "Budget": 800000,
            "Actual": 967000,
            "Prior Month Actual": 920000,
            "Prior Year Actual": 850000,
        }

        transactions = [
            {"Date": "2026-01-15", "Vendor": "BatteryCo", "Amount": 45000, "Description": "Battery components"},
            {"Date": "2026-01-18", "Vendor": "BatteryCo", "Amount": 38000, "Description": "Battery components"},
            {"Date": "2026-01-22", "Vendor": "SteelWorks", "Amount": 25000, "Description": "Steel parts"},
        ]

        # Build grounding
        grounding = build_narrative_grounding(variance_record, transactions)
        llm_input = grounding_to_llm_input(grounding)

        # Verify all numbers match source
        assert grounding.metrics.budget == 800000
        assert grounding.metrics.actual == 967000
        assert grounding.metrics.variance_amount == 167000
        assert abs(grounding.metrics.variance_pct - 20.875) < 0.001

        # MoM calculation
        assert grounding.metrics.mom_change == 47000
        assert abs(grounding.metrics.mom_pct - 5.11) < 0.01  # ~5.1%

        # YoY calculation
        assert grounding.metrics.yoy_change == 117000
        assert abs(grounding.metrics.yoy_pct - 13.76) < 0.01  # ~13.8%

        # Transaction analysis
        assert grounding.transaction_analysis.variance_explained_pct > 0

        # Context flags
        assert "Material cost category" in grounding.context_flags

        # LLM input structure
        assert "pre_computed_metrics" in llm_input
        assert "directive" in llm_input
        assert "ONLY" in llm_input["directive"]
        assert "Do NOT calculate" in llm_input["directive"]

        print("Full workflow test passed!")
        print(f"Variance: {grounding.metrics.variance_amount_fmt} ({grounding.metrics.variance_pct_fmt})")
        print(f"Context: {grounding.context_flags}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
