"""
Professional Excel export for the financial variance report.
Generates a formatted multi-sheet workbook with all variance data,
management actions, email records, and audit logs.
"""
import os
import io
from datetime import datetime, timezone
from typing import Optional, List

import pandas as pd
try:
    import openpyxl
    from openpyxl.styles import (
        Font, PatternFill, Alignment, Border, Side, numbers
    )
    from openpyxl.utils import get_column_letter
    OPENXLSX_AVAILABLE = True
except ImportError:
    OPENXLSX_AVAILABLE = False

from src.database import (
    get_all_variance_items, get_all_actions, get_all_email_records,
    get_all_responses, get_all_explanations_for_action,
    get_all_audit_logs,
)
from src.workflow_service import ACTION_STATUSES, WORKFLOW_STATUSES


# ─── Style helpers ────────────────────────────────────────────────────────────

def _get_workbook() -> "openpyxl.Workbook":
    return openpyxl.Workbook()


HEADER_FILL = PatternFill("solid", fgColor="1F3864")   # dark navy
SUBHEADER_FILL = PatternFill("solid", fgColor="2E75B6")  # medium blue
ALT_ROW_FILL = PatternFill("solid", fgColor="DCE6F1")    # light blue
WARN_FILL = PatternFill("solid", fgColor="FFE699")       # amber
ERROR_FILL = PatternFill("solid", fgColor="FF7F7F")      # red
GREEN_FILL = PatternFill("solid", fgColor="C6EFCE")      # green
RED_FILL = PatternFill("solid", fgColor="FFC7CE")        # light red
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
TITLE_FONT = Font(name="Calibri", bold=True, size=14, color="1F3864")
NORMAL_FONT = Font(name="Calibri", size=10)
BOLD_FONT = Font(name="Calibri", bold=True, size=10)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right", vertical="center")

THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

CURRENCY_FMT = '_($* #,##0_);_($* (#,##0);_($* "-"_);_(@_)'
PCT_FMT = '0.0%'
DATE_FMT = "mmm dd, yyyy"


def _apply_header(ws, row: int, col: int, value: str,
                   width: Optional[int] = None) -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.font = HEADER_FONT
    cell.fill = HEADER_FILL
    cell.alignment = CENTER
    cell.border = BORDER


def _apply_title(ws, row: int, col: int, value: str, span: int = 1) -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.font = TITLE_FONT
    cell.alignment = LEFT
    if span > 1:
        ws.merge_cells(start_row=row, start_column=col,
                       end_row=row, end_column=col + span - 1)


def _auto_col_width(ws, min_w: int = 10, max_w: int = 50) -> None:
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            try:
                val = str(cell.value) if cell.value else ""
                if len(val) > max_len:
                    max_len = len(val)
            except Exception:
                pass
        ws.column_dimensions[col_letter].width = min(
            max_w, max(min_w, max_len + 2)
        )


def _fmt_currency(ws, row: int, col: int) -> None:
    ws.cell(row=row, column=col).number_format = CURRENCY_FMT


def _fmt_pct(ws, row: int, col: int) -> None:
    ws.cell(row=row, column=col).number_format = PCT_FMT


def _freeze_and_filter(ws, row: int = 2, col: int = 1) -> None:
    ws.freeze_panes = ws.cell(row=row, column=col)
    ws.auto_filter.ref = ws.dimensions


# ─── Export Functions ─────────────────────────────────────────────────────────

def generate_excel_report(
    period: str,
    total_budget: float,
    total_actual: float,
    report_status: str = "Preliminary",
) -> bytes:
    """
    Main entry point. Returns a bytes object suitable for download.
    """
    if not OPENXLSX_AVAILABLE:
        raise ImportError("openpyxl is required for Excel export. Install it with: pip install openpyxl")

    wb = _get_workbook()
    wb.remove(wb.active)

    # ── Sheet 1: Executive Summary ─────────────────────────────────────────
    _build_exec_summary(wb, period, total_budget, total_actual, report_status)

    # ── Sheet 2: Complete Variance Results ──────────────────────────────────
    _build_variance_results(wb)

    # ── Sheet 3: Final Variance Explanations ────────────────────────────────
    _build_variance_explanations(wb)

    # ── Sheet 4: Management Actions ─────────────────────────────────────────
    _build_actions_sheet(wb)

    # ── Sheet 5: Email Correspondence ────────────────────────────────────────
    _build_email_sheet(wb)

    # ── Sheet 6: Transaction Evidence ───────────────────────────────────────
    _build_transaction_evidence(wb)

    # ── Sheet 7: Audit Log ───────────────────────────────────────────────────
    _build_audit_sheet(wb)

    # ── Sheet 8: Validation Warnings ────────────────────────────────────────
    _build_validation_sheet(wb)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _build_exec_summary(wb, period: str, total_budget: float, total_actual: float, report_status: str) -> None:
    ws = wb.create_sheet("Executive Summary")
    ws.sheet_view.showGridLines = False

    _apply_title(ws, 1, 1, "FP&A Variance Analysis Report", 4)
    ws.row_dimensions[1].height = 24

    now = datetime.now(timezone.utc).strftime("%B %d, %Y at %H:%M UTC")
    _apply_title(ws, 2, 1, f"Reporting Period: {period}  |  Generated: {now}  |  Status: {report_status}", 4)
    ws.row_dimensions[2].height = 18
    ws.cell(row=2, column=1).font = Font(name="Calibri", italic=True, size=10, color="595959")

    net_var = total_actual - total_budget
    gross_unfav = max(0, net_var)
    gross_fav = abs(min(0, net_var))

    kpis = [
        ("Total Budget", total_budget, True),
        ("Total Actual", total_actual, True),
        ("Net Variance", net_var, True),
        ("Gross Unfavorable", gross_unfav, True),
        ("Gross Favorable", gross_fav, True),
        ("Report Status", report_status, False),
    ]

    ws.cell(row=4, column=1, value="Key Metrics")
    ws.cell(row=4, column=1).font = Font(name="Calibri", bold=True, size=12, color="1F3864")
    ws.merge_cells("A4:D4")

    row = 5
    for label, value, is_currency in kpis:
        ws.cell(row=row, column=1, value=label).font = BOLD_FONT
        cell = ws.cell(row=row, column=2, value=value)
        if is_currency:
            cell.number_format = CURRENCY_FMT
            cell.alignment = RIGHT
        row += 1

    ws.cell(row=row + 1, column=1, value="Legend")
    ws.cell(row=row + 1, column=1).font = Font(name="Calibri", bold=True, size=12, color="1F3864")

    legend = [
        (f"{CENTER}Status Legend{CENTER}", HEADER_FILL, BOLD_FONT),
        ("Completed / Closed", GREEN_FILL, NORMAL_FONT),
        ("In Progress / Open", ALT_ROW_FILL, NORMAL_FONT),
        ("Overdue / Attention Needed", WARN_FILL, NORMAL_FONT),
        ("Cancelled / Not Actionable", ERROR_FILL, NORMAL_FONT),
    ]
    row += 2
    for label, fill, font in legend:
        c = ws.cell(row=row, column=1, value=label)
        c.fill = fill
        c.font = font
        c.border = BORDER
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
        row += 1

    for col in range(1, 5):
        ws.column_dimensions[get_column_letter(col)].width = 22
    _auto_col_width(ws)


def _build_variance_results(wb) -> None:
    ws = wb.create_sheet("Complete Variance Results")
    ws.sheet_view.showGridLines = False

    _apply_title(ws, 1, 1, "Complete Variance Results", 16)

    items = get_all_variance_items()
    headers = [
        "Variance ID", "Period", "Department", "Project ID", "Project Name",
        "Cost Center", "Account Code", "Account Name", "Variance Category",
        "Budget", "Actual", "Variance", "Variance %", "Direction",
        "Materiality", "Pattern", "Confidence", "Reconciliation Status",
    ]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    for r_idx, item in enumerate(items, 3):
        row_data = [
            item.variance_id, item.period, item.department, item.project_id,
            item.project_name, item.cost_center, item.account_code,
            item.account_name, item.variance_category,
            item.budget_amount, item.actual_amount,
            item.variance_amount, item.variance_pct / 100 if item.variance_pct else 0,
            item.direction, item.materiality, item.pattern,
            item.ai_confidence / 100 if item.ai_confidence else 0,
            item.reconciliation_status,
        ]
        for c_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.font = NORMAL_FONT
            if c_idx in (10, 11, 12):  # Budget, Actual, Variance
                cell.number_format = CURRENCY_FMT
                if c_idx == 12 and val and val < 0:
                    cell.fill = GREEN_FILL
                elif c_idx == 12 and val and val > 0:
                    cell.fill = RED_FILL
            elif c_idx == 13:  # Variance %
                cell.number_format = PCT_FMT
            elif c_idx == 17:  # Confidence
                cell.number_format = PCT_FMT
            elif c_idx == 18:  # Reconciliation Status
                if val == "Reconciled":
                    cell.fill = GREEN_FILL
                elif val == "Partially Explained":
                    cell.fill = WARN_FILL
                elif val == "Not Reconciled":
                    cell.fill = ERROR_FILL

    _freeze_and_filter(ws, row=2)
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 18
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 12


def _build_variance_explanations(wb) -> None:
    ws = wb.create_sheet("Final Variance Explanations")
    ws.sheet_view.showGridLines = False
    _apply_title(ws, 1, 1, "Final Variance Explanations", 14)

    actions = get_all_actions()
    headers = [
        "Variance ID", "Action ID", "AI Preliminary Explanation",
        "Business Owner Response", "AI Response Summary",
        "Finance Final Explanation", "Final Classification",
        "Recurring Amount", "Timing Amount", "One-time Amount",
        "Unexplained Amount", "Forecast Impact",
        "Approved By", "Approved Date",
    ]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    for r_idx, action in enumerate(actions, 3):
        explanations = get_all_explanations_for_action(action.action_id)
        # Use latest approved
        approved = next((e for e in explanations if e.approved_at), None)
        exp = approved or (explanations[0] if explanations else None)
        row_data = [
            action.variance_id,
            action.action_id,
            "",  # AI preliminary (from session data, not in DB in Phase 1)
            "",  # Business response (separate sheet)
            exp.ai_response_summary if exp else "",
            exp.final_explanation if exp else "",
            exp.final_classification if exp else "",
            exp.recurring_amount if exp else 0,
            exp.timing_amount if exp else 0,
            exp.one_time_amount if exp else 0,
            exp.unexplained_amount if exp else 0,
            exp.forecast_impact if exp else "",
            exp.approved_by if exp else "",
            exp.approved_at.strftime(DATE_FMT) if exp and exp.approved_at else "",
        ]
        for c_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.font = NORMAL_FONT
            cell.alignment = LEFT
            if c_idx in (8, 9, 10, 11):
                cell.number_format = CURRENCY_FMT

    _freeze_and_filter(ws, row=2)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["C"].width = 40
    ws.column_dimensions["F"].width = 40
    for col in range(1, len(headers) + 1):
        if ws.column_dimensions[get_column_letter(col)].width < 15:
            ws.column_dimensions[get_column_letter(col)].width = 15


def _build_actions_sheet(wb) -> None:
    ws = wb.create_sheet("Management Actions")
    ws.sheet_view.showGridLines = False
    _apply_title(ws, 1, 1, "Management Actions", 12)

    actions = get_all_actions()
    headers = [
        "Action ID", "Variance ID", "Action", "Owner", "Owner Email",
        "Due Date", "Workflow Status", "Action Status", "Forecast Impact",
        "Reminder Count", "Completion Date",
    ]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    for r_idx, action in enumerate(actions, 3):
        row_data = [
            action.action_id,
            action.variance_id,
            action.action_description,
            action.owner_name,
            action.owner_email,
            action.due_date,
            action.workflow_status,
            action.action_status,
            action.forecast_impact,
            action.reminder_count,
            action.closed_at.strftime(DATE_FMT) if action.closed_at else "",
        ]
        for c_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.font = NORMAL_FONT
            cell.alignment = LEFT
            if c_idx == 7:  # Workflow Status
                if val == "Closed":
                    cell.fill = GREEN_FILL
                elif val == "Overdue":
                    cell.fill = ERROR_FILL
                elif val in ("Awaiting Response",):
                    cell.fill = WARN_FILL
            elif c_idx == 8:  # Action Status
                if val == "Completed":
                    cell.fill = GREEN_FILL
                elif val == "Not Actionable":
                    cell.fill = ERROR_FILL
                elif val == "In Progress":
                    cell.fill = ALT_ROW_FILL

    _freeze_and_filter(ws, row=2)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["C"].width = 40
    ws.column_dimensions["D"].width = 20
    ws.column_dimensions["K"].width = 15


def _build_email_sheet(wb) -> None:
    ws = wb.create_sheet("Email Correspondence")
    ws.sheet_view.showGridLines = False
    _apply_title(ws, 1, 1, "Email Correspondence", 10)

    emails = get_all_email_records()
    headers = [
        "Action ID", "Variance ID", "Sender", "Recipient", "CC",
        "Subject", "Sent Date", "Response Date", "Gmail Thread ID",
        "Original Business Response",
    ]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    for r_idx, email in enumerate(emails, 3):
        row_data = [
            email.action_id,
            email.variance_id,
            email.sender,
            email.recipient,
            email.cc,
            email.subject,
            email.sent_at.strftime(DATE_FMT) if email.sent_at else "",
            email.response_received_at.strftime(DATE_FMT) if email.response_received_at else "",
            email.gmail_thread_id or "",
            "",  # Original response (in Business Responses sheet)
        ]
        for c_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.font = NORMAL_FONT
            cell.alignment = LEFT

    _freeze_and_filter(ws, row=2)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["F"].width = 40


def _build_transaction_evidence(wb) -> None:
    ws = wb.create_sheet("Transaction Evidence")
    ws.sheet_view.showGridLines = False
    _apply_title(ws, 1, 1, "Transaction Evidence (from GL data)", 10)

    headers = [
        "Variance ID", "Action ID", "Transaction ID",
        "Posting Date", "Project ID", "Vendor",
        "Description", "Amount", "PO Number", "Journal Type",
    ]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    # Phase 1: no transaction linkage in DB yet — show placeholder
    ws.cell(row=3, column=1, value="Transaction evidence will be linked from GL data in a future update.")
    ws.merge_cells("A3:J3")
    ws.cell(row=3, column=1).alignment = LEFT

    _freeze_and_filter(ws, row=2)
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 18


def _build_audit_sheet(wb) -> None:
    ws = wb.create_sheet("Audit Log")
    ws.sheet_view.showGridLines = False
    _apply_title(ws, 1, 1, "Audit Log", 7)

    logs = get_all_audit_logs(limit=1000)
    headers = [
        "Timestamp", "User", "Entity Type", "Entity ID",
        "Action", "Old Value", "New Value",
    ]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    for r_idx, log in enumerate(logs, 3):
        row_data = [
            log.changed_at.strftime(DATE_FMT + " HH:MM") if log.changed_at else "",
            log.changed_by,
            log.entity_type,
            log.entity_id,
            log.action,
            log.old_value,
            log.new_value,
        ]
        for c_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.font = NORMAL_FONT
            cell.alignment = LEFT

    _freeze_and_filter(ws, row=2)
    ws.column_dimensions["C"].width = 22
    ws.column_dimensions["D"].width = 28
    ws.column_dimensions["E"].width = 25
    ws.column_dimensions["F"].width = 30
    ws.column_dimensions["G"].width = 30


def _build_validation_sheet(wb) -> None:
    ws = wb.create_sheet("Validation Warnings")
    ws.sheet_view.showGridLines = False
    _apply_title(ws, 1, 1, "Validation Warnings", 6)

    headers = ["Variance ID", "Action ID", "Warning Type", "Severity", "Description", "Resolution Status"]
    for i, h in enumerate(headers, 1):
        _apply_header(ws, 2, i, h)

    # Run validation for all actions
    from src.workflow_service import validate_close_conditions
    from src.database import get_variance_item

    warnings_collected = []
    actions = get_all_actions()
    for action in actions:
        var = get_variance_item(action.variance_id)
        if not var:
            continue
        fin_exp = None
        from src.database import get_all_explanations_for_action
        explanations = get_all_explanations_for_action(action.action_id)
        fin_exp = next((e for e in explanations if e.approved_at), None)
        if fin_exp:
            can_close, warns = validate_close_conditions(
                action.action_id, var.variance_amount,
                fin_exp.recurring_amount, fin_exp.timing_amount,
                fin_exp.one_time_amount, fin_exp.unexplained_amount,
            )
            for w in warns:
                warnings_collected.append((
                    action.variance_id, action.action_id,
                    "Closure Validation", "High" if "required" in w.lower() or "reconciliation" in w.lower() else "Medium",
                    w, "Open",
                ))

    for r_idx, (var_id, act_id, wtype, severity, desc, status) in enumerate(warnings_collected, 3):
        row_data = [var_id, act_id, wtype, severity, desc, status]
        for c_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = BORDER
            cell.font = NORMAL_FONT
            cell.alignment = LEFT
            if c_idx == 4:  # Severity
                if val == "High":
                    cell.fill = ERROR_FILL
                elif val == "Medium":
                    cell.fill = WARN_FILL

    _freeze_and_filter(ws, row=2)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["E"].width = 50
    ws.column_dimensions["F"].width = 18
