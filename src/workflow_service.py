"""
Workflow service — manages status transitions, action lifecycle, and overdue logic.
"""
from datetime import datetime, date
from typing import Optional, List

from src.database import (
    upsert_action, get_action, get_all_actions,
    upsert_email_record, get_latest_email_for_action,
    upsert_business_response, get_response_for_action,
    upsert_finance_explanation, get_latest_explanation_for_action,
    get_next_version_number, insert_audit,
)
from src.schemas_workflow import (
    ManagementActionRecord, EmailRecord, BusinessResponseRecord,
    FinanceExplanationRecord,
)


# ─── Status Constants ─────────────────────────────────────────────────────────

ACTION_STATUSES = [
    "Action Required", "In Progress", "Monitoring", "Completed", "Not Actionable"
]

WORKFLOW_STATUSES = [
    "Draft",
    "Finance Review",
    "Approved to Send",
    "Sent to Owner",
    "Awaiting Response",
    "Response Received",
    "Finance Validation",
    "Closed",
    "Overdue",
    "Cancelled",
]

# Who can approve transitions
APPROVAL_REQUIRED_STATUSES = ["Finance Review", "Finance Validation"]


# ─── Transition Rules ─────────────────────────────────────────────────────────

ALLOWED_TRANSITIONS: dict[str, list[str]] = {
    "Draft":                 ["Finance Review", "Cancelled"],
    "Finance Review":        ["Approved to Send", "Draft", "Cancelled"],
    "Approved to Send":      ["Sent to Owner", "Finance Review"],
    "Sent to Owner":         ["Awaiting Response", "Cancelled"],
    "Awaiting Response":     ["Response Received", "Overdue", "Cancelled"],
    "Overdue":               ["Response Received", "Awaiting Response"],
    "Response Received":     ["Finance Validation", "Awaiting Response", "Cancelled"],
    "Finance Validation":    ["Closed", "Response Received", "Cancelled"],
    "Closed":                ["Reopened"],
    "Cancelled":             [],
}


def can_transition(from_status: str, to_status: str) -> bool:
    return to_status in ALLOWED_TRANSITIONS.get(from_status, [])


# ─── Overdue Logic ────────────────────────────────────────────────────────────

def compute_workflow_status(action: ManagementActionRecord) -> str:
    """Recompute workflow status based on due date and response state."""
    if action.workflow_status in ("Closed", "Cancelled"):
        return action.workflow_status

    response = get_response_for_action(action.action_id)
    if response and response.original_response:
        if action.workflow_status == "Awaiting Response":
            return "Response Received"
        if action.workflow_status == "Overdue":
            return "Response Received"

    today = date.today()
    if action.due_date:
        try:
            due = datetime.strptime(action.due_date, "%Y-%m-%d").date()
        except ValueError:
            try:
                due = datetime.strptime(action.due_date, "%B %d, %Y").date()
            except ValueError:
                try:
                    due = datetime.strptime(action.due_date, "%b %d, %Y").date()
                except ValueError:
                    due = today

        if action.workflow_status == "Awaiting Response" and due < today:
            return "Overdue"

    return action.workflow_status


# ─── Action Lifecycle Operations ───────────────────────────────────────────────

def transition_action(action_id: str, to_status: str, changed_by: str = "Finance") -> tuple[bool, str]:
    action = get_action(action_id)
    if not action:
        return False, "Action not found."

    current = compute_workflow_status(action)
    if not can_transition(current, to_status):
        return False, f"Cannot transition from '{current}' to '{to_status}'."

    old_status = action.workflow_status
    updates: dict[str, Optional[str]] = {"workflow_status": to_status}
    if to_status == "Closed":
        updates["closed_at"] = datetime.now(timezone.utc).isoformat()
        updates["action_status"] = "Completed"
    elif to_status == "Cancelled":
        updates["action_status"] = "Not Actionable"
    elif to_status in ("Draft", "Finance Review", "Approved to Send"):
        updates["action_status"] = "Action Required"
    elif to_status in ("Sent to Owner", "Awaiting Response"):
        updates["action_status"] = "In Progress"
    elif to_status == "Response Received":
        updates["action_status"] = "In Progress"
    elif to_status == "Finance Validation":
        updates["action_status"] = "In Progress"
    elif to_status == "Reopened":
        updates["workflow_status"] = "Finance Validation"
        updates["action_status"] = "In Progress"
        updates["closed_at"] = None

    for field, value in updates.items():
        upsert_action_field(action_id, field, value)

    insert_audit(
        entity_type="management_action",
        entity_id=action_id,
        action="workflow_status_change",
        old_value=old_status,
        new_value=updates.get("workflow_status", old_status),
        changed_by=changed_by,
    )
    return True, "Transitioned successfully."


def upsert_action_field(action_id: str, field: str, value) -> None:
    allowed = {
        "owner_name", "owner_email", "due_date", "action_status",
        "workflow_status", "forecast_impact", "action_description",
        "reminder_count", "last_reminder_at", "closed_at",
    }
    if field not in allowed:
        raise ValueError(f"Field '{field}' is not allowed.")
    upsert_action(ManagementActionRecord(
        action_id=action_id,
        variance_id=get_action(action_id).variance_id if get_action(action_id) else "",
        **{field: value},
    ))


def save_email_draft(
    action_id: str,
    variance_id: str,
    recipient: str,
    cc: str,
    subject: str,
    body: str,
) -> int:
    record = EmailRecord(
        action_id=action_id,
        variance_id=variance_id,
        recipient=recipient,
        cc=cc,
        subject=subject,
        email_body=body,
        status="Draft",
    )
    insert_audit("email_record", action_id, "email_draft_saved",
                 new_value=f"To: {recipient}")
    return upsert_email_record(record)


def approve_email_and_send(
    action_id: str,
    sender: str,
) -> tuple[bool, str]:
    """
    Approve the current draft email for sending.
    Returns (success, message).
    In Phase 1 (no Gmail), just marks as approved-to-send.
    """
    action = get_action(action_id)
    if not action:
        return False, "Action not found."

    current = compute_workflow_status(action)
    if current not in ("Finance Review", "Approved to Send"):
        return False, "Email must be in Finance Review or Approved to Send status before sending."

    email = get_latest_email_for_action(action_id)
    if not email:
        return False, "No email draft found."

    upsert_email_record(EmailRecord(
        email_record_id=email.email_record_id,
        action_id=action_id,
        variance_id=action.variance_id,
        sender=sender,
        recipient=email.recipient,
        cc=email.cc,
        subject=email.subject,
        email_body=email.email_body,
        status="Approved to Send",
    ))

    transition_action(action_id, "Approved to Send")
    insert_audit("email_record", action_id, "email_approved_to_send",
                 new_value=f"To: {email.recipient}")
    return True, "Email approved. Gmail sending is not configured in Phase 1."


def save_business_response(
    action_id: str,
    variance_id: str,
    respondent: str,
    original_response: str,
    response_date: Optional[datetime] = None,
    gmail_message_id: Optional[str] = None,
    gmail_thread_id: Optional[str] = None,
) -> int:
    existing = get_response_for_action(action_id)
    record = BusinessResponseRecord(
        response_id=existing.response_id if existing else None,
        action_id=action_id,
        variance_id=variance_id,
        respondent=respondent,
        original_response=original_response,
        response_date=response_date or datetime.now(timezone.utc),
        gmail_message_id=gmail_message_id,
        gmail_thread_id=gmail_thread_id,
    )
    insert_audit("business_response", action_id, "response_recorded",
                 new_value=f"Respondent: {respondent}")
    return upsert_business_response(record)


def update_response_ai_summary(
    action_id: str,
    ai_summary: str,
    ai_root_cause: str,
    ai_classification: str,
    ai_forecast_impact: str,
    ai_recurring: float,
    ai_timing: float,
    ai_one_time: float,
    unresolved: str,
) -> None:
    existing = get_response_for_action(action_id)
    if not existing:
        return
    upsert_business_response(BusinessResponseRecord(
        response_id=existing.response_id,
        action_id=action_id,
        variance_id=existing.variance_id,
        respondent=existing.respondent,
        original_response=existing.original_response,
        ai_response_summary=ai_summary,
        ai_extracted_root_cause=ai_root_cause,
        ai_extracted_classification=ai_classification,
        ai_extracted_forecast_impact=ai_forecast_impact,
        ai_extracted_recurring_amount=ai_recurring,
        ai_extracted_timing_amount=ai_timing,
        ai_extracted_one_time_amount=ai_one_time,
        unresolved_questions=unresolved,
        response_date=existing.response_date,
        gmail_message_id=existing.gmail_message_id,
        gmail_thread_id=existing.gmail_thread_id,
    ))


def save_finance_draft(
    action_id: str,
    variance_id: str,
    root_cause: str,
    explanation: str,
    classification: str,
    recurring: float,
    timing: float,
    one_time: float,
    unexplained: float,
    forecast_impact: str,
    management_action: str,
    finance_comment: str,
) -> int:
    version = get_next_version_number(action_id)
    record = FinanceExplanationRecord(
        action_id=action_id,
        variance_id=variance_id,
        version_number=version,
        final_root_cause=root_cause,
        final_explanation=explanation,
        final_classification=classification,
        recurring_amount=recurring,
        timing_amount=timing,
        one_time_amount=one_time,
        unexplained_amount=unexplained,
        forecast_impact=forecast_impact,
        management_action=management_action,
        finance_comment=finance_comment,
    )
    insert_audit("finance_explanation", action_id, "finance_draft_saved",
                 new_value=f"v{version}")
    return upsert_finance_explanation(record)


def approve_final_explanation(
    action_id: str,
    variance_id: str,
    root_cause: str,
    explanation: str,
    classification: str,
    recurring: float,
    timing: float,
    one_time: float,
    unexplained: float,
    forecast_impact: str,
    management_action: str,
    finance_comment: str,
    approved_by: str = "Finance",
) -> tuple[bool, str, str]:
    """
    Save and approve a final explanation, creating a new version.
    Returns (success, message, explanation_id).
    """
    version = get_next_version_number(action_id)
    now = datetime.now(timezone.utc)
    record = FinanceExplanationRecord(
        action_id=action_id,
        variance_id=variance_id,
        version_number=version,
        final_root_cause=root_cause,
        final_explanation=explanation,
        final_classification=classification,
        recurring_amount=recurring,
        timing_amount=timing,
        one_time_amount=one_time,
        unexplained_amount=unexplained,
        forecast_impact=forecast_impact,
        management_action=management_action,
        finance_comment=finance_comment,
        approved_by=approved_by,
        approved_at=now,
    )
    insert_audit("finance_explanation", action_id, "final_explanation_approved",
                 new_value=f"v{version} by {approved_by}")
    return True, f"Version {version} approved.", str(upsert_finance_explanation(record))


def validate_close_conditions(
    action_id: str,
    variance_amount: float,
    recurring: float = 0.0,
    timing: float = 0.0,
    one_time: float = 0.0,
    unexplained: float = 0.0,
) -> tuple[bool, List[str]]:
    """
    Check all preconditions for closing an action.
    Uses the stored FinanceExplanationRecord as the source of truth for
    recurring/timing/one_time/unexplained amounts; the optional float
    parameters are provided by the caller (from the UI) and are used
    directly since the caller always saves first.
    Returns (can_close, list_of_warnings).
    """
    warnings: list[str] = []
    action = get_action(action_id)
    if not action:
        return False, ["Action not found."]

    # Finance approval check — read from stored record
    fin_exp = get_latest_explanation_for_action(action_id)
    if not fin_exp or not fin_exp.approved_at:
        warnings.append("Finance approval is required before closing.")

    # Reconciliation check — use caller's (UI) values directly
    # since the UI always saves to DB before calling this function
    tolerance = max(1000, abs(variance_amount) * 0.01)
    explained = recurring + timing + one_time
    gap = abs(explained + unexplained - variance_amount)
    if gap > tolerance:
        warnings.append(
            f"Reconciliation gap of ${gap:,.0f} exceeds tolerance of ${tolerance:,.0f} — "
            "variance is not fully explained."
        )

    # Owner check
    if action.owner_name in ("TBD", "", None):
        warnings.append("Owner is not assigned.")

    # Explanation blank check
    if fin_exp and not fin_exp.final_explanation.strip():
        warnings.append("Final explanation text is blank.")

    can_close = len([w for w in warnings if "required" in w.lower() or "reconciliation" in w.lower()]) == 0
    return can_close, warnings


def increment_reminder(action_id: str) -> int:
    action = get_action(action_id)
    if not action:
        return 0
    new_count = action.reminder_count + 1
    upsert_action_field(action_id, "reminder_count", new_count)
    upsert_action_field(action_id, "last_reminder_at", datetime.now(timezone.utc).isoformat())
    insert_audit("management_action", action_id, "reminder_sent",
                 new_value=f"count={new_count}")
    return new_count
