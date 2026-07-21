"""Tests for anomaly detector module."""

import pytest
import pandas as pd
import numpy as np
from src.anomaly_detector import AnomalyDetector


class TestAnomalyDetector:
    """Test suite for AnomalyDetector class."""
    
    @pytest.fixture
    def sample_transactions(self):
        """Create sample transaction data."""
        return pd.DataFrame({
            "Date": pd.date_range("2024-01-01", periods=10),
            "Account": ["Revenue"] * 5 + ["Expenses"] * 5,
            "Description": ["Sale"] * 10,
            "Debit": [100, 150, 200, 5000, 120, 80, 90, 110, 95, 105],
            "Credit": [0] * 10
        })
    
    @pytest.fixture
    def anomaly_detector(self):
        """Create AnomalyDetector instance."""
        return AnomalyDetector(zscore_threshold=2.0)
    
    def test_detect_anomalies(self, anomaly_detector, sample_transactions):
        """Test anomaly detection."""
        anomalies = anomaly_detector.detect_anomalies(sample_transactions)
        
        assert isinstance(anomalies, pd.DataFrame)
        assert len(anomalies) > 0
    
    def test_get_severity(self, anomaly_detector):
        """Test severity classification."""
        assert anomaly_detector._get_severity(5.0) == "Critical"
        assert anomaly_detector._get_severity(3.5) == "High"
        assert anomaly_detector._get_severity(2.8) == "Medium"
        assert anomaly_detector._get_severity(2.2) == "Low"
    
    def test_detect_debit_anomalies(self, anomaly_detector, sample_transactions):
        """Test debit anomaly detection."""
        anomalies = anomaly_detector._detect_debit_anomalies(sample_transactions)
        
        assert isinstance(anomalies, list)
    
    def test_detect_credit_anomalies(self, anomaly_detector, sample_transactions):
        """Test credit anomaly detection."""
        transactions_with_credits = sample_transactions.copy()
        transactions_with_credits["Credit"] = [100, 150, 200, 5000, 120, 80, 90, 110, 95, 105]
        transactions_with_credits["Debit"] = [0] * 10
        
        anomalies = anomaly_detector._detect_credit_anomalies(transactions_with_credits)
        
        assert isinstance(anomalies, list)
    
    def test_empty_dataframe(self, anomaly_detector):
        """Test handling of empty DataFrame."""
        empty_df = pd.DataFrame(columns=["Date", "Account", "Description", "Debit", "Credit"])
        anomalies = anomaly_detector.detect_anomalies(empty_df)
        
        assert anomalies.empty
    
    def test_insufficient_data(self, anomaly_detector):
        """Test handling of insufficient data points."""
        small_df = pd.DataFrame({
            "Date": ["2024-01-01", "2024-01-02"],
            "Account": ["Revenue", "Revenue"],
            "Description": ["Sale", "Sale"],
            "Debit": [100, 200],
            "Credit": [0, 0]
        })
        anomalies = anomaly_detector.detect_anomalies(small_df)
        
        assert isinstance(anomalies, pd.DataFrame)
