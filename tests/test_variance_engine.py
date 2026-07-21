"""Tests for variance engine module."""

import pytest
import pandas as pd
import numpy as np
from src.variance_engine import VarianceEngine


class TestVarianceEngine:
    """Test suite for VarianceEngine class."""
    
    @pytest.fixture
    def sample_budget_actual(self):
        """Create sample budget vs actual data."""
        return pd.DataFrame({
            "Account": ["Revenue", "COGS", "Marketing", "Salaries"],
            "Budget": [100000, 60000, 15000, 40000],
            "Actual": [95000, 65000, 18000, 38000]
        })
    
    @pytest.fixture
    def variance_engine(self):
        """Create VarianceEngine instance."""
        return VarianceEngine()
    
    def test_calculate_variances(self, variance_engine, sample_budget_actual):
        """Test variance calculation."""
        result = variance_engine.calculate_variances(sample_budget_actual)
        
        assert "Variance" in result.columns
        assert "Variance_Pct" in result.columns
        assert "Variance_Abs" in result.columns
        assert "Variance_Type" in result.columns
        
        assert result.loc[result["Account"] == "Revenue", "Variance"].values[0] == -5000
        assert result.loc[result["Account"] == "COGS", "Variance"].values[0] == 5000
    
    def test_classify_variance(self, variance_engine):
        """Test variance classification."""
        assert variance_engine._classify_variance(1000) == "Favorable"
        assert variance_engine._classify_variance(-1000) == "Unfavorable"
        assert variance_engine._classify_variance(0) == "On Budget"
    
    def test_summarize_variances(self, variance_engine, sample_budget_actual):
        """Test variance summary generation."""
        variances = variance_engine.calculate_variances(sample_budget_actual)
        summary = variance_engine.summarize_variances(variances)
        
        assert summary["total_budget"] == 215000
        assert summary["total_actual"] == 216000
        assert summary["total_variance"] == 1000
        assert summary["favorable_count"] == 2
        assert summary["unfavorable_count"] == 2
    
    def test_identify_significant_variances(self, variance_engine, sample_budget_actual):
        """Test significant variance detection."""
        variances = variance_engine.calculate_variances(sample_budget_actual)
        significant = variance_engine.identify_significant_variances(variances, threshold_pct=10.0)
        
        assert len(significant) == 3
    
    def test_categorize_by_account_type(self, variance_engine, sample_budget_actual):
        """Test account categorization."""
        variances = variance_engine.calculate_variances(sample_budget_actual)
        variances["Account"] = ["4000-Revenue", "5000-COGS", "6100-Marketing", "6200-Salaries"]
        
        categories = variance_engine.categorize_by_account_type(variances)
        
        assert "Revenue" in categories
        assert "Cost of Goods Sold" in categories
        assert "Operating Expenses" in categories
