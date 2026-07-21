from typing import Literal, Optional
from pydantic import BaseModel, Field


class EvidenceSource(BaseModel):
    """A single evidence source for variance explanation."""
    type: str = Field(description="Source type: GL Transaction, Historical Comment, Procurement Report, etc.")
    reference: str = Field(description="Reference ID or location")
    snippet: str = Field(description="Brief excerpt from the source")


class VarianceDriver(BaseModel):
    driver_name: str = Field(description="Name of the variance driver (e.g. Raw-material price increases)")
    impact_amount: float = Field(description="Dollar impact in dollars (positive = unfavorable, negative = favorable)")
    direction: Literal["Unfavorable", "Favorable"] = Field(
        default="Unfavorable",
        description="Direction of this driver"
    )
    source_note: Optional[str] = Field(
        default=None,
        description="Evidence source for this driver (e.g. GL transaction references)"
    )


class ManagementAction(BaseModel):
    owner: str = Field(default="TBD", description="Who owns this action")
    action_description: str = Field(description="Specific action to take")
    due_date: Optional[str] = Field(default=None, description="Target date (e.g. August 15, 2026)")
    forecast_impact: Optional[str] = Field(default=None, description="Expected impact on Q3 forecast")
    status: Literal["Action required", "In progress", "Monitoring", "Completed"] = "Action required"


class VarianceExplanation(BaseModel):
    account_name: str
    variance_amount: float
    variance_direction: str
    variance_percentage: float

    variance_drivers: list[VarianceDriver] = Field(
        default_factory=list,
        description="Structured list of variance drivers with quantified impacts"
    )
    unexplained_variance: float = Field(
        default=0.0,
        description="Portion of total variance not explained by drivers (dollars)"
    )
    business_explanation: str = Field(
        description="Plain-language explanation linking drivers to business context"
    )
    is_recurring: bool = Field(
        description="Whether this variance is likely to recur in future periods"
    )
    recurring_impact: float = Field(
        default=0.0,
        description="Dollar amount classified as recurring operational impact"
    )
    timing_impact: float = Field(
        default=0.0,
        description="Dollar amount classified as potential timing/one-time impact"
    )
    management_action: Optional[ManagementAction] = Field(
        default=None,
        description="Management action with owner, due date, and forecast impact"
    )
    confidence_score: float = Field(
        ge=0, le=100,
        description="AI confidence in the explanation (0-100%)"
    )
    evidence_sources: list[EvidenceSource] = Field(
        default_factory=list,
        description="List of evidence sources with type and reference"
    )
