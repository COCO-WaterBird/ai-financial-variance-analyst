"""Tests for explanation generator module."""

import pytest
import pandas as pd
from unittest.mock import Mock, patch
from src.explanation_generator import ExplanationGenerator


class TestExplanationGenerator:
    """Test suite for ExplanationGenerator class."""
    
    @pytest.fixture
    def mock_rag_engine(self):
        """Create mock RAG engine."""
        mock = Mock()
        mock.retrieve_by_account.return_value = [
            {"content": "Historical: Seasonal variation in Q4"},
            {"content": "Historical: Marketing campaign increase"}
        ]
        return mock
    
    @pytest.fixture
    def sample_variances(self):
        """Create sample variance data."""
        return pd.DataFrame({
            "Account": ["Revenue", "Marketing", "COGS"],
            "Budget": [100000, 15000, 60000],
            "Actual": [85000, 20000, 55000],
            "Variance": [-15000, 5000, -5000],
            "Variance_Pct": [-15.0, 33.3, -8.3],
            "Variance_Type": ["Unfavorable", "Favorable", "Unfavorable"]
        })
    
    @pytest.fixture
    def sample_historical(self):
        """Create sample historical data."""
        return pd.DataFrame({
            "Account": ["Revenue", "Marketing", "COGS"],
            "Period": ["Q4 2023", "Q3 2023", "Q2 2023"],
            "Comment": [
                "Seasonal holiday sales",
                "Increased advertising spend",
                "Supplier cost reduction"
            ],
            "Category": ["Seasonal", "Marketing", "COGS"]
        })
    
    def test_initialization(self, mock_rag_engine):
        """Test explanation generator initialization."""
        generator = ExplanationGenerator(mock_rag_engine)
        
        assert generator.rag_engine == mock_rag_engine
        assert generator.model == "gpt-4"
    
    def test_get_context_with_rag(self, mock_rag_engine):
        """Test context retrieval from RAG engine."""
        generator = ExplanationGenerator(mock_rag_engine)
        context = generator._get_context("Revenue", None)
        
        assert "Seasonal variation" in context or "Marketing campaign" in context
    
    def test_get_context_with_historical(self, mock_rag_engine, sample_historical):
        """Test context retrieval from historical data."""
        generator = ExplanationGenerator(mock_rag_engine)
        context = generator._get_context("Revenue", sample_historical)
        
        assert len(context) > 0
    
    def test_generate_explanations(self, mock_rag_engine, sample_variances):
        """Test explanation generation."""
        generator = ExplanationGenerator(mock_rag_engine)
        explanations = generator.generate_explanations(sample_variances)
        
        assert len(explanations) == len(sample_variances)
        assert all("Explanation" in exp for exp in explanations)
        assert all("Account" in exp for exp in explanations)
    
    def test_fallback_explanation(self, mock_rag_engine):
        """Test fallback explanation when no AI client."""
        generator = ExplanationGenerator(mock_rag_engine)
        generator.client = None
        
        explanation = generator._generate_fallback_explanation(
            "Revenue", -15000, -15.0
        )
        
        assert "Revenue" in explanation
        assert "fell short" in explanation
        assert "$15,000" in explanation
    
    def test_build_explanation_prompt(self, mock_rag_engine):
        """Test prompt building."""
        generator = ExplanationGenerator(mock_rag_engine)
        prompt = generator._build_explanation_prompt(
            account="Revenue",
            variance=-15000,
            variance_pct=-15.0,
            context="Some context"
        )
        
        assert "Revenue" in prompt
        assert "-15000" in prompt or "$-15,000" in prompt
        assert "Some context" in prompt
    
    def test_explanation_includes_direction(self, mock_rag_engine):
        """Test that explanations include variance direction."""
        generator = ExplanationGenerator(mock_rag_engine)
        generator.client = None
        
        favorable = generator._generate_fallback_explanation("Sales", 5000, 10.0)
        unfavorable = generator._generate_fallback_explanation("Expenses", -3000, -15.0)
        
        assert "exceeded" in favorable
        assert "fell short" in unfavorable
