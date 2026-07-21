"""Report exporter module for variance analysis output."""

from pathlib import Path
from typing import Dict, List, Any

import pandas as pd
import xlsxwriter


class ReportExporter:
    """Exports variance analysis results to Excel format."""
    
    def __init__(self, output_path: Path):
        """Initialize the report exporter.
        
        Args:
            output_path: Path for the output Excel file
        """
        self.output_path = Path(output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
    
    def export(
        self,
        variances: pd.DataFrame,
        variance_summary: Dict,
        anomalies: pd.DataFrame,
        transaction_insights: Dict,
        explanations: List[Dict]
    ) -> Path:
        """Export all analysis results to Excel.
        
        Args:
            variances: Calculated variance data
            variance_summary: Variance summary statistics
            anomalies: Detected anomalies
            transaction_insights: Transaction analysis results
            explanations: Generated explanations
            
        Returns:
            Path to the exported file
        """
        with pd.ExcelWriter(self.output_path, engine="xlsxwriter") as writer:
            self._write_variance_sheet(variances, writer)
            self._write_summary_sheet(variance_summary, writer)
            self._write_anomalies_sheet(anomalies, writer)
            self._write_transactions_sheet(transaction_insights, writer)
            self._write_explanations_sheet(explanations, writer)
        
        return self.output_path
    
    def _write_variance_sheet(
        self, variances: pd.DataFrame, writer: pd.ExcelWriter
    ) -> None:
        """Write variance analysis sheet.
        
        Args:
            variances: Variance DataFrame
            writer: Excel writer
        """
        sheet_name = "Variance Analysis"
        
        df = variances.copy()
        df["Variance"] = df["Variance"].apply(lambda x: f"${x:,.2f}" if pd.notna(x) else "N/A")
        df["Variance_Pct"] = df["Variance_Pct"].apply(lambda x: f"{x:.1f}%" if pd.notna(x) else "N/A")
        df["Variance_Abs"] = df["Variance_Abs"].apply(lambda x: f"${x:,.2f}" if pd.notna(x) else "N/A")
        df["Budget"] = df["Budget"].apply(lambda x: f"${x:,.2f}" if pd.notna(x) else "N/A")
        df["Actual"] = df["Actual"].apply(lambda x: f"${x:,.2f}" if pd.notna(x) else "N/A")
        
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        workbook = writer.book
        worksheet = writer.sheets[sheet_name]
        
        header_format = workbook.add_format({
            "bold": True,
            "bg_color": "#4472C4",
            "font_color": "white",
            "border": 1
        })
        
        for col_num, value in enumerate(df.columns.values):
            worksheet.write(0, col_num, value, header_format)
        
        worksheet.set_column(0, len(df.columns), 18)
    
    def _write_summary_sheet(
        self, summary: Dict, writer: pd.ExcelWriter
    ) -> None:
        """Write summary statistics sheet.
        
        Args:
            summary: Summary dictionary
            writer: Excel writer
        """
        sheet_name = "Summary"
        
        summary_data = [
            ["Metric", "Value"],
            ["Total Budget", f"${summary.get('total_budget', 0):,.2f}"],
            ["Total Actual", f"${summary.get('total_actual', 0):,.2f}"],
            ["Total Variance", f"${summary.get('total_variance', 0):,.2f}"],
            ["Variance %", f"{summary.get('variance_pct', 0):.2f}%"],
            ["Favorable Items", summary.get('favorable_count', 0)],
            ["Unfavorable Items", summary.get('unfavorable_count', 0)],
            ["On Budget Items", summary.get('on_budget_count', 0)],
            ["Mean Variance %", f"{summary.get('mean_variance_pct', 0):.2f}%"],
            ["Std Dev Variance %", f"{summary.get('std_variance_pct', 0):.2f}%"],
        ]
        
        df = pd.DataFrame(summary_data[1:], columns=summary_data[0])
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        workbook = writer.book
        worksheet = writer.sheets[sheet_name]
        
        header_format = workbook.add_format({
            "bold": True,
            "bg_color": "#4472C4",
            "font_color": "white",
            "border": 1
        })
        
        for col_num, value in enumerate(df.columns.values):
            worksheet.write(0, col_num, value, header_format)
        
        worksheet.set_column(0, 1, 25)
    
    def _write_anomalies_sheet(
        self, anomalies: pd.DataFrame, writer: pd.ExcelWriter
    ) -> None:
        """Write anomalies detection sheet.
        
        Args:
            anomalies: Anomalies DataFrame
            writer: Excel writer
        """
        sheet_name = "Anomalies"
        
        if anomalies.empty:
            df = pd.DataFrame(columns=["Type", "Account", "Description", "Value", "Z_Score", "Severity"])
        else:
            df = anomalies.copy()
            if "Value" in df.columns:
                df["Value"] = df["Value"].apply(lambda x: f"${x:,.2f}" if pd.notna(x) else "N/A")
        
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        workbook = writer.book
        worksheet = writer.sheets[sheet_name]
        
        header_format = workbook.add_format({
            "bold": True,
            "bg_color": "#C00000",
            "font_color": "white",
            "border": 1
        })
        
        for col_num, value in enumerate(df.columns.values):
            worksheet.write(0, col_num, value, header_format)
        
        worksheet.set_column(0, len(df.columns), 18)
    
    def _write_transactions_sheet(
        self, insights: Dict, writer: pd.ExcelWriter
    ) -> None:
        """Write transaction analysis sheet.
        
        Args:
            insights: Transaction insights dictionary
            writer: Excel writer
        """
        sheet_name = "Transaction Insights"
        
        summary = insights.get("summary", {})
        summary_data = [
            ["Metric", "Value"],
            ["Total Transactions", summary.get("total_transactions", 0)],
            ["Total Debits", f"${summary.get('total_debits', 0):,.2f}"],
            ["Total Credits", f"${summary.get('total_credits', 0):,.2f}"],
            ["Net Balance", f"${summary.get('net_balance', 0):,.2f}"],
            ["Unique Accounts", summary.get("unique_accounts", 0)],
        ]
        
        df = pd.DataFrame(summary_data[1:], columns=summary_data[0])
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        workbook = writer.book
        worksheet = writer.sheets[sheet_name]
        
        header_format = workbook.add_format({
            "bold": True,
            "bg_color": "#4472C4",
            "font_color": "white",
            "border": 1
        })
        
        for col_num, value in enumerate(df.columns.values):
            worksheet.write(0, col_num, value, header_format)
        
        worksheet.set_column(0, 1, 25)
    
    def _write_explanations_sheet(
        self, explanations: List[Dict], writer: pd.ExcelWriter
    ) -> None:
        """Write AI explanations sheet.
        
        Args:
            explanations: List of explanation dictionaries
            writer: Excel writer
        """
        sheet_name = "Explanations"
        
        df = pd.DataFrame(explanations)
        
        df.to_excel(writer, sheet_name=sheet_name, index=False)
        
        workbook = writer.book
        worksheet = writer.sheets[sheet_name]
        
        header_format = workbook.add_format({
            "bold": True,
            "bg_color": "#70AD47",
            "font_color": "white",
            "border": 1
        })
        
        for col_num, value in enumerate(df.columns.values):
            worksheet.write(0, col_num, value, header_format)
        
        worksheet.set_column(0, 1, 20)
        worksheet.set_column(2, 2, 80)
        worksheet.set_column(3, 3, 15)
