"""
Unit tests for materiality_policy module.

Tests verify that materiality thresholds are correctly configured
and applied based on policy rules.
"""

import pytest
import json
import os
from src.materiality_policy import (
    MaterialityPolicy,
    MaterialityThreshold,
    ThresholdMode,
    DEFAULT_POLICY,
    MANUFACTURING_POLICY,
    SERVICE_POLICY,
    get_policy,
)


class TestMaterialityThreshold:
    """Test individual threshold logic."""

    def test_both_mode_requires_both(self):
        """BOTH mode: must exceed amount AND percentage."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
        )

        # $60K on $1M budget = 6% - exceeds BOTH
        assert threshold.is_material(1_000_000, 60_000) is True

        # $60K on $2M budget = 3% - exceeds amount but NOT percentage
        assert threshold.is_material(2_000_000, 60_000) is False

        # $30K on $500K budget = 6% - exceeds percentage but NOT amount
        assert threshold.is_material(500_000, 30_000) is False

        # $30K on $1M budget = 3% - exceeds neither
        assert threshold.is_material(1_000_000, 30_000) is False

    def test_either_mode_requires_either(self):
        """EITHER mode: must exceed amount OR percentage."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.EITHER,
        )

        # $60K on $2M = 3% - exceeds amount only
        assert threshold.is_material(2_000_000, 60_000) is True

        # $30K on $500K = 6% - exceeds percentage only
        assert threshold.is_material(500_000, 30_000) is True

        # $30K on $1M = 3% - exceeds neither
        assert threshold.is_material(1_000_000, 30_000) is False

    def test_amount_only_mode(self):
        """AMOUNT_ONLY mode: only amount threshold matters, percentage is ignored."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.AMOUNT_ONLY,
        )

        # $60K > $50K threshold - material regardless of percentage
        assert threshold.is_material(1_000_000, 60_000) is True
        # $30K < $50K threshold - not material regardless of percentage
        assert threshold.is_material(1_000_000, 30_000) is False
        # $30K < $50K even though 3000% - amount threshold not met
        assert threshold.is_material(1_000, 30_000) is False

    def test_percentage_only_mode(self):
        """PERCENTAGE_ONLY mode: only percentage threshold matters, amount is ignored."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.PERCENTAGE_ONLY,
        )

        # 3% < 5% threshold - not material regardless of amount
        assert threshold.is_material(1_000_000, 30_000) is False
        # 10% > 5% threshold - material regardless of amount ($100 is material!)
        assert threshold.is_material(1_000_000, 100_000) is True

    def test_zero_budget_handling(self):
        """Zero budget should not cause division errors."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
        )

        # Zero budget - percentage is undefined
        assert threshold.is_material(0, 10_000) is False

    def test_negative_variances(self):
        """Negative variances (favorable) should be treated same as positive."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
        )

        # -$60K on $1M = -6%
        assert threshold.is_material(1_000_000, -60_000) is True

        # $30K favorable on $1M = 3%
        assert threshold.is_material(1_000_000, -30_000) is False

    def test_explanation(self):
        """Explanations should be human-readable."""
        threshold = MaterialityThreshold(
            amount_threshold=50_000,
            percentage_threshold=5.0,
            mode=ThresholdMode.BOTH,
        )

        explanation = threshold.get_explanation(1_000_000, 60_000)
        assert "MATERIAL" in explanation
        assert "$60,000" in explanation or "60,000" in explanation
        assert "6.0%" in explanation


class TestMaterialityPolicy:
    """Test policy-level threshold selection."""

    def test_default_threshold(self):
        """Policy should use default for unrecognized categories."""
        policy = MaterialityPolicy()

        threshold = policy.get_threshold_for_account("Random Account Name")
        assert threshold == policy.default

    def test_category_matching(self):
        """Policy should use category-specific thresholds when matched."""
        threshold = MANUFACTURING_POLICY.get_threshold_for_account("Raw Materials - Components")
        assert threshold.category == "materials"
        assert threshold.amount_threshold == 50_000

        threshold = MANUFACTURING_POLICY.get_threshold_for_account("Direct Labor - Manufacturing")
        assert threshold.category == "labor"
        assert threshold.amount_threshold == 30_000

    def test_partial_match(self):
        """Partial category name matching should work."""
        threshold = MANUFACTURING_POLICY.get_threshold_for_account("Packaging Materials")
        assert threshold.category == "materials"

    def test_case_insensitive(self):
        """Category matching should be case-insensitive."""
        threshold1 = MANUFACTURING_POLICY.get_threshold_for_account("MATERIALS")
        threshold2 = MANUFACTURING_POLICY.get_threshold_for_account("materials")
        threshold3 = MANUFACTURING_POLICY.get_threshold_for_account("Materials")

        assert threshold1 == threshold2 == threshold3

    def test_filter_material_variances(self):
        """Filter should correctly separate material and immaterial variances."""
        import pandas as pd

        policy = MaterialityPolicy(
            default=MaterialityThreshold(
                amount_threshold=50_000,
                percentage_threshold=5.0,
                mode=ThresholdMode.BOTH,
            )
        )

        test_data = pd.DataFrame([
            {"Account Name": "Account A", "Budget": 1_000_000, "Actual": 1_060_000},  # $60K, 6% - material
            {"Account Name": "Account B", "Budget": 1_000_000, "Actual": 1_020_000},  # $20K, 2% - immaterial
            {"Account Name": "Account C", "Budget": 500_000, "Actual": 540_000},      # $40K, 8% - immaterial (amount < $50K)
            {"Account Name": "Account D", "Budget": 500_000, "Actual": 510_000},      # $10K, 2% - immaterial
        ])

        material_df, immaterial_df, summary, log = policy.filter_material_variances(test_data)

        assert summary["total_variances"] == 4
        assert summary["material_count"] == 1  # Only Account A
        assert summary["immaterial_count"] == 3
        assert len(material_df) == 1
        assert len(immaterial_df) == 3

        # Verify materiality flags are set correctly
        assert material_df["is_material"].all() == True
        assert immaterial_df["is_material"].all() == False


class TestPolicyPersistence:
    """Test policy save/load."""

    def test_to_dict(self):
        """Policy should serialize to dictionary."""
        policy = MaterialityPolicy(
            default=MaterialityThreshold(
                amount_threshold=100_000,
                percentage_threshold=10.0,
                mode=ThresholdMode.EITHER,
            )
        )

        data = policy.to_dict()

        assert data["default"]["amount_threshold"] == 100_000
        assert data["default"]["percentage_threshold"] == 10.0
        assert data["default"]["mode"] == "either"

    def test_from_dict(self):
        """Policy should deserialize from dictionary."""
        data = {
            "default": {
                "amount_threshold": 75_000,
                "percentage_threshold": 7.5,
                "mode": "both",
                "description": "Custom",
            },
            "category_thresholds": {
                "test_cat": {
                    "amount_threshold": 25_000,
                    "percentage_threshold": 3.0,
                    "mode": "amount",
                    "description": "Test category",
                }
            },
            "min_items_for_analysis": 5,
            "max_items_for_analysis": 15,
        }

        policy = MaterialityPolicy.from_dict(data)

        assert policy.default.amount_threshold == 75_000
        assert policy.default.mode == ThresholdMode.BOTH
        assert "test_cat" in policy.category_thresholds
        assert policy.min_items_for_analysis == 5

    def test_json_roundtrip(self):
        """Policy should survive JSON roundtrip."""
        original = MANUFACTURING_POLICY
        json_str = json.dumps(original.to_dict(), indent=2)
        restored = MaterialityPolicy.from_dict(json.loads(json_str))

        assert restored.default.amount_threshold == original.default.amount_threshold
        assert restored.category_thresholds["materials"].mode == original.category_thresholds["materials"].mode


class TestPredefinedPolicies:
    """Test that predefined policies are valid."""

    def test_default_policy(self):
        """Default policy should be usable."""
        assert DEFAULT_POLICY.default.amount_threshold == 50_000
        assert DEFAULT_POLICY.default.percentage_threshold == 5.0
        assert DEFAULT_POLICY.default.mode == ThresholdMode.BOTH

    def test_manufacturing_policy(self):
        """Manufacturing policy should have category thresholds."""
        assert "materials" in MANUFACTURING_POLICY.category_thresholds
        assert "labor" in MANUFACTURING_POLICY.category_thresholds
        assert "overhead" in MANUFACTURING_POLICY.category_thresholds

        # CapEx should use EITHER mode
        assert MANUFACTURING_POLICY.category_thresholds["capex"].mode == ThresholdMode.EITHER

    def test_service_policy(self):
        """Service policy should have lower thresholds."""
        assert SERVICE_POLICY.default.amount_threshold < DEFAULT_POLICY.default.amount_threshold
        assert SERVICE_POLICY.default.percentage_threshold > DEFAULT_POLICY.default.percentage_threshold

    def test_get_policy(self):
        """get_policy should return correct policy by name."""
        assert get_policy("default") == DEFAULT_POLICY
        assert get_policy("manufacturing") == MANUFACTURING_POLICY
        assert get_policy("service") == SERVICE_POLICY
        assert get_policy("unknown") == DEFAULT_POLICY  # Falls back to default


class TestIntegration:
    """Integration tests with real scenarios."""

    def test_real_world_scenario(self):
        """Test with realistic FP&A data using manufacturing policy."""
        import pandas as pd

        policy = MANUFACTURING_POLICY

        # Real variance data
        test_data = pd.DataFrame([
            {
                "Account Name": "Raw Materials - Battery Components",
                "Budget": 800_000,
                "Actual": 967_000,  # $167K unfavorable, 20.9% - materials threshold: >$75K AND >3%
            },
            {
                "Account Name": "Direct Labor - Assembly",
                "Budget": 400_000,
                "Actual": 420_000,  # $20K unfavorable, 5% - labor threshold: >$30K AND >4%
            },
            {
                "Account Name": "Overhead - Utilities Plant",
                "Budget": 100_000,
                "Actual": 115_000,  # $15K unfavorable, 15% - overhead: >10% (percentage-only)
            },
            {
                "Account Name": "Office Supplies",
                "Budget": 50_000,
                "Actual": 51_000,  # $1K unfavorable, 2% - default threshold: >$25K AND >3%
            },
        ])

        material_df, immaterial_df, summary, log = policy.filter_material_variances(test_data)

        # Raw Materials: $167K, 20.9% - exceeds $75K AND 3% -> material
        # Direct Labor: $20K, 5% - below $30K amount threshold -> immaterial
        # Overhead Utilities: $15K, 15% - overhead uses percentage-only, 15% > 10% -> material
        # Office Supplies: $1K, 2% - neither threshold met -> immaterial

        assert summary["material_count"] == 2
        assert summary["immaterial_count"] == 2

        # Materials variance should be material
        materials_row = material_df[material_df["Account Name"].str.contains("Raw Materials")]
        assert len(materials_row) == 1

        # Office supplies should be immaterial
        office_row = immaterial_df[immaterial_df["Account Name"].str.contains("Office")]
        assert len(office_row) == 1

        # Overhead - should be material (uses percentage-only mode)
        overhead_row = material_df[material_df["Account Name"].str.contains("Overhead")]
        assert len(overhead_row) == 1

        print(f"\nMateriality Filter Summary:")
        print(f"Total variances: {summary['total_variances']}")
        print(f"Material: {summary['material_count']}")
        print(f"Immaterial: {summary['immaterial_count']}")
        print(f"Filter logic: {summary['filter_logic']}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
