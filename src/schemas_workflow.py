from typing import Literal, Optional
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime


class EvidenceSource(BaseModel):
    """A single evidence source for variance explanation."""
    type: str = Field(description="Source type: GL Transaction, Historical Comment, Procurement Report, etc.")
    reference: str = Field(description="Reference ID or location")
    snippet: str = Field(description="Brief excerpt from the source")


class VarianceDriver(BaseModel):
    driver_name: str = Field(description="Name of the variance driver")
    impact_amount: float = Field(description="Dollar impact (positive = unfavorable)")
    direction: Literal["Unfavorable", "Favorable"] = "Unfavorable"
    source_note: Optional[str] = None


class ManagementAction(BaseModel):
    owner: str = "TBD"
    action_description: str = Field(description="Specific action to take")
    due_date: Optional[str] = None
    forecast_impact: Optional[str] = None
    status: Literal["Action required", "In progress", "Monitoring", "Completed"] = "Action required"


class VarianceExplanation(BaseModel):
    account_name: str
    variance_amount: float
    variance_direction: str
    variance_percentage: float
    variance_drivers: list[VarianceDriver] = Field(default_factory=list)
    unexplained_variance: float = 0.0
    business_explanation: str = ""
    is_recurring: bool = False
    recurring_impact: float = 0.0
    timing_impact: float = 0.0
    management_action: Optional[ManagementAction] = None
    confidence_score: float = Field(ge=0, le=100, default=0.0)
    evidence_sources: list[EvidenceSource] = Field(default_factory=list)


# ─── Workflow Models ────────────────────────────────────────────────────────

class ActionStatusEnum(str):
    values = (
        "Action Required",
        "In Progress",
        "Monitoring",
        "Completed",
        "Not Actionable",
    )


class WorkflowStatusEnum:
    values = (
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
    )


# ─── Persistent Data Transfer Objects ────────────────────────────────────────

class VarianceItemRecord(BaseModel):
    variance_id: str
    period: str
    department: str
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    cost_center: Optional[str] = None
    account_code: Optional[str] = None
    account_name: Optional[str] = None
    variance_category: Optional[str] = None
    budget_amount: float = 0.0
    actual_amount: float = 0.0
    variance_amount: float = 0.0
    variance_pct: float = 0.0
    direction: str = "N/A"
    materiality: str = "N/A"
    pattern: str = "N/A"
    ai_confidence: float = 0.0
    reconciliation_status: str = "N/A"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ManagementActionRecord(BaseModel):
    action_id: str
    variance_id: str
    owner_name: str = "TBD"
    owner_email: str = ""
    due_date: Optional[str] = None
    action_status: str = "Action Required"
    workflow_status: str = "Draft"
    forecast_impact: str = ""
    action_description: str = ""
    reminder_count: int = 0
    last_reminder_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class EmailRecord(BaseModel):
    email_record_id: Optional[int] = None
    action_id: str
    variance_id: str
    gmail_message_id: Optional[str] = None
    gmail_thread_id: Optional[str] = None
    sender: str = ""
    recipient: str = ""
    cc: str = ""
    subject: str = ""
    email_body: str = ""
    sent_at: Optional[datetime] = None
    response_received_at: Optional[datetime] = None
    status: str = "Draft"

    model_config = ConfigDict(from_attributes=True)


class BusinessResponseRecord(BaseModel):
    response_id: Optional[int] = None
    action_id: str
    variance_id: str
    respondent: str = ""
    original_response: str = ""
    ai_response_summary: str = ""
    ai_extracted_root_cause: str = ""
    ai_extracted_classification: str = ""
    ai_extracted_forecast_impact: str = ""
    ai_extracted_recurring_amount: float = 0.0
    ai_extracted_timing_amount: float = 0.0
    ai_extracted_one_time_amount: float = 0.0
    unresolved_questions: str = ""
    response_date: Optional[datetime] = None
    gmail_message_id: Optional[str] = None
    gmail_thread_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class FinanceExplanationRecord(BaseModel):
    explanation_id: Optional[int] = None
    action_id: str
    variance_id: str
    version_number: int = 1
    final_root_cause: str = ""
    final_explanation: str = ""
    final_classification: str = ""
    recurring_amount: float = 0.0
    timing_amount: float = 0.0
    one_time_amount: float = 0.0
    unexplained_amount: float = 0.0
    forecast_impact: str = ""
    management_action: str = ""
    finance_comment: str = ""
    approved_by: str = ""
    approved_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class AuditLogRecord(BaseModel):
    audit_id: Optional[int] = None
    entity_type: str
    entity_id: str
    action: str
    old_value: str = ""
    new_value: str = ""
    changed_by: str = "Finance"
    changed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
