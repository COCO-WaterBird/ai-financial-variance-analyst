"""
Tests for Phase 1 workflow components:
- Stable ID generation
- Workflow status transitions
- Reconciliation validation
- Action closure rules
- Email/Response persistence
- Excel export generation
"""
import os
import sys
import tempfile
import pytest

# Set workflow DB path to a temp file before any imports
_test_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
os.environ["WORKFLOW_DB_PATH"] = _test_db.name

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.id_generator import generate_variance_id, generate_action_id
from src.database import (
    init_db, upsert_variance_item, upsert_action, get_all_actions,
    upsert_email_record, get_latest_email_for_action,
    upsert_business_response, get_response_for_action,
    upsert_finance_explanation, get_latest_explanation_for_action,
    get_next_version_number, insert_audit, get_audit_for_entity,
)
from src.schemas_workflow import (
    VarianceItemRecord, ManagementActionRecord,
    EmailRecord, BusinessResponseRecord, FinanceExplanationRecord,
)
from src.workflow_service import (
    can_transition, compute_workflow_status,
    transition_action, validate_close_conditions,
    ACTION_STATUSES, WORKFLOW_STATUSES, ALLOWED_TRANSITIONS,
)
from src.variance_validation import reconcile_variance, validate_action_closure
from src.excel_export import generate_excel_report


# ─── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def fresh_db():
    """Re-initialize DB before each test using a fresh temp file."""
    import importlib, src.database as db_module
    # Create a new temp file for each test
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    os.environ["WORKFLOW_DB_PATH"] = tmp.name
    # Reset module-level DB_PATH
    db_module.DB_PATH = tmp.name
    init_db()
    yield
    # Cleanup
    try:
        os.unlink(tmp.name)
    except OSError:
        pass


@pytest.fixture
def sample_variance():
    return VarianceItemRecord(
        variance_id="VAR-2026-Q1-RD-SBC-3f2a1b",
        period="2026-Q1",
        department="R&D",
        project_id="SBC",
        cost_center="CC-001",
        account_code="6100",
        account_name="Salaries",
        budget_amount=1_000_000.0,
        actual_amount=1_150_000.0,
        variance_amount=150_000.0,
        variance_pct=15.0,
        direction="Unfavorable",
        materiality="Material",
        ai_confidence=85.0,
    )


@pytest.fixture
def sample_action(sample_variance):
    upsert_variance_item(sample_variance)
    return ManagementActionRecord(
        action_id="ACT-2026-Q1-RD-SBC-001",
        variance_id=sample_variance.variance_id,
        owner_name="John Smith",
        owner_email="jsmith@company.com",
        due_date="2026-02-15",
        action_status="Action Required",
        workflow_status="Draft",
        forecast_impact="$150K unfavorable",
        action_description="Investigate R&D headcount variance",
    )


# ─── ID Generation Tests ─────────────────────────────────────────────────────

class TestStableIdGeneration:
    def test_variance_id_is_deterministic(self):
        id1 = generate_variance_id(
            period="2026-Q1", department="R&D", project_id="SBC",
            cost_center="CC-001", account_code="6100",
        )
        id2 = generate_variance_id(
            period="2026-Q1", department="R&D", project_id="SBC",
            cost_center="CC-001", account_code="6100",
        )
        assert id1 == id2
        assert id1.startswith("VAR-")

    def test_variance_id_differs_with_different_keys(self):
        id1 = generate_variance_id(
            period="2026-Q1", department="R&D",
        )
        id2 = generate_variance_id(
            period="2026-Q2", department="R&D",
        )
        assert id1 != id2

    def test_variance_id_case_insensitive(self):
        id1 = generate_variance_id(period="2026-Q1", department="R&D")
        id2 = generate_variance_id(period="2026-q1", department="r&d")
        assert id1 == id2

    def test_variance_id_handles_none_inputs(self):
        id1 = generate_variance_id(period="2026-Q1", department=None, project_id=None)
        assert id1.startswith("VAR-")

    def test_action_id_is_deterministic(self):
        id1 = generate_action_id(
            period="2026-Q1", department="R&D", project_id="SBC",
            sequence=1,
        )
        id2 = generate_action_id(
            period="2026-Q1", department="R&D", project_id="SBC",
            sequence=1,
        )
        assert id1 == id2

    def test_action_id_sequence_increments(self):
        id1 = generate_action_id(period="2026-Q1", department="R&D", sequence=1)
        id2 = generate_action_id(period="2026-Q1", department="R&D", sequence=2)
        assert id1 != id2
        assert "001" in id1
        assert "002" in id2


# ─── Database Tests ──────────────────────────────────────────────────────────

class TestDatabasePersistence:
    def test_variance_item_roundtrip(self, sample_variance):
        upsert_variance_item(sample_variance)
        from src.database import get_variance_item
        fetched = get_variance_item(sample_variance.variance_id)
        assert fetched is not None
        assert fetched.variance_id == sample_variance.variance_id
        assert fetched.variance_amount == sample_variance.variance_amount

    def test_action_roundtrip(self, sample_action):
        upsert_action(sample_action)
        fetched = get_all_actions()
        assert any(a.action_id == sample_action.action_id for a in fetched)

    def test_email_record_roundtrip(self, sample_action):
        upsert_action(sample_action)
        email = EmailRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            recipient="jsmith@company.com",
            subject="Test Subject",
            email_body="Hello world",
            status="Draft",
        )
        rid = upsert_email_record(email)
        assert rid > 0
        fetched = get_latest_email_for_action(sample_action.action_id)
        assert fetched is not None
        assert fetched.subject == "Test Subject"
        assert fetched.status == "Draft"

    def test_business_response_roundtrip(self, sample_action):
        upsert_action(sample_action)
        resp = BusinessResponseRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            respondent="John Smith",
            original_response="We hired 2 extra contractors.",
        )
        rid = upsert_business_response(resp)
        assert rid > 0
        fetched = get_response_for_action(sample_action.action_id)
        assert fetched is not None
        assert fetched.respondent == "John Smith"
        assert fetched.original_response == "We hired 2 extra contractors."

    def test_finance_explanation_versioning(self, sample_action):
        upsert_action(sample_action)
        exp1 = FinanceExplanationRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            version_number=1,
            final_explanation="First draft",
        )
        upsert_finance_explanation(exp1)
        assert get_next_version_number(sample_action.action_id) == 2

        exp2 = FinanceExplanationRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            version_number=2,
            final_explanation="Second draft",
        )
        upsert_finance_explanation(exp2)
        assert get_next_version_number(sample_action.action_id) == 3

        # Latest should be version 2
        latest = get_latest_explanation_for_action(sample_action.action_id)
        assert latest.version_number == 2
        assert latest.final_explanation == "Second draft"

    def test_audit_log_inserted(self, sample_action):
        upsert_action(sample_action)
        insert_audit("management_action", sample_action.action_id,
                     "test_action", old_value="old", new_value="new")
        logs = get_audit_for_entity("management_action", sample_action.action_id)
        assert len(logs) >= 1
        assert any(log.action == "test_action" for log in logs)


# ─── Workflow Transition Tests ───────────────────────────────────────────────

class TestWorkflowTransitions:
    def test_allowed_transitions_draft(self):
        assert can_transition("Draft", "Finance Review")
        assert can_transition("Draft", "Cancelled")
        assert not can_transition("Draft", "Closed")
        assert not can_transition("Draft", "Sent to Owner")

    def test_allowed_transitions_finance_review(self):
        assert can_transition("Finance Review", "Approved to Send")
        assert can_transition("Finance Review", "Draft")
        assert can_transition("Finance Review", "Cancelled")

    def test_allowed_transitions_awaiting_response(self):
        assert can_transition("Awaiting Response", "Response Received")
        assert can_transition("Awaiting Response", "Overdue")
        assert can_transition("Awaiting Response", "Cancelled")

    def test_allowed_transitions_closed(self):
        assert can_transition("Closed", "Reopened")

    def test_allowed_transitions_cancelled(self):
        assert not can_transition("Cancelled", "Draft")

    def test_all_statuses_defined(self):
        for s in WORKFLOW_STATUSES:
            assert s in ALLOWED_TRANSITIONS


# ─── Reconciliation Tests ─────────────────────────────────────────────────────

class TestReconciliation:
    def test_reconciled_exact(self):
        status, gap, tol = reconcile_variance(100_000, 60_000, 20_000, 10_000, 10_000)
        assert status == "Reconciled"
        assert gap < 0.01

    def test_reconciled_within_tolerance(self):
        # $500 gap on $100K variance = 0.5% < 1%, within $1000 tol
        status, gap, tol = reconcile_variance(100_000, 60_000, 20_000, 10_000, 9_500)
        assert status == "Within Tolerance"
        assert tol == 1000.0

    def test_reconciled_large_variance_tolerance(self):
        # $500K variance: tolerance = 1% = $5000
        status, gap, tol = reconcile_variance(500_000, 300_000, 100_000, 50_000, 45_000)
        assert status == "Within Tolerance"
        assert tol == 5000.0

    def test_not_reconciled(self):
        # $10K unexplained on $100K variance with $50K other = 60K explained vs 100K variance → 40K gap
        # Actually: unexplained=100000 → explained(50000) + unexplained(100000) - 100000 = 50000 gap → Not Reconciled
        status, gap, tol = reconcile_variance(100_000, 30_000, 10_000, 10_000, 100_000)
        assert status == "Not Reconciled"
        assert gap == 50_000

    def test_partial_reconciliation(self):
        # $20K recurring + $30K timing + $30K one-time = $80K explained; $25K unexplained
        # gap = $80K + $25K - $100K = $5K, tol = $1K → Partially Explained
        status, gap, tol = reconcile_variance(100_000, 20_000, 30_000, 30_000, 25_000)
        assert status == "Partially Explained"
        assert gap == 5_000

    def test_zero_variance(self):
        status, gap, tol = reconcile_variance(0, 0, 0, 0, 0)
        assert status == "Reconciled"


# ─── Action Closure Validation Tests ─────────────────────────────────────────

class TestActionClosure:
    def test_cannot_close_without_finance_approval(self, sample_action):
        upsert_action(sample_action)
        can_close, warns = validate_close_conditions(
            sample_action.action_id, 150_000.0,
            90_000.0, 30_000.0, 20_000.0, 10_000.0,
        )
        assert not can_close
        assert any("approval" in w.lower() for w in warns)

    def test_cannot_close_without_reconciliation(self, sample_action):
        upsert_action(sample_action)
        # Add finance explanation (realistic amounts that don't reconcile)
        exp = FinanceExplanationRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            version_number=1,
            final_explanation="Final explanation.",
            recurring_amount=30_000.0,
            timing_amount=10_000.0,
            one_time_amount=10_000.0,
            unexplained_amount=50_000.0,
            approved_by="Finance",
            approved_at="2026-01-15",
        )
        upsert_finance_explanation(exp)
        # rec=30K + tim=10K + ot=10K = 50K explained; unexplained=50K → gap=50K > tol=1.5K
        can_close, warns = validate_close_conditions(
            sample_action.action_id, 150_000.0,
            30_000.0, 10_000.0, 10_000.0, 50_000.0,
        )
        assert not can_close
        assert any("reconciliation" in w.lower() for w in warns)

    def test_can_close_when_all_conditions_met(self, sample_action):
        upsert_action(sample_action)
        exp = FinanceExplanationRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            version_number=1,
            final_explanation="All conditions met.",
            recurring_amount=60_000.0,
            timing_amount=30_000.0,
            one_time_amount=20_000.0,
            unexplained_amount=40_000.0,
            approved_by="Finance",
            approved_at="2026-01-15",
        )
        upsert_finance_explanation(exp)
        # rec=60K + tim=30K + ot=20K = 110K; unexplained=40K → gap=0
        can_close, warns = validate_close_conditions(
            sample_action.action_id, 150_000.0,
            60_000.0, 30_000.0, 20_000.0, 40_000.0,
        )
        assert can_close
        assert len([w for w in warns
                    if "required" in w.lower() or "reconciliation" in w.lower()]) == 0


# ─── Email / Response Tests ──────────────────────────────────────────────────

class TestEmailAndResponse:
    def test_email_draft_saved(self, sample_action):
        upsert_action(sample_action)
        email = EmailRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            recipient="jsmith@company.com",
            subject="Action Required: Variance",
            email_body="Please investigate.",
            status="Draft",
        )
        rid = upsert_email_record(email)
        assert rid > 0
        fetched = get_latest_email_for_action(sample_action.action_id)
        assert fetched.status == "Draft"

    def test_response_saved(self, sample_action):
        upsert_action(sample_action)
        resp = BusinessResponseRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            respondent="John Smith",
            original_response="We hired 2 extra contractors in January.",
        )
        rid = upsert_business_response(resp)
        assert rid > 0
        fetched = get_response_for_action(sample_action.action_id)
        assert fetched.respondent == "John Smith"


# ─── Excel Export Tests ──────────────────────────────────────────────────────

class TestExcelExport:
    def test_excel_report_generates(self, sample_variance, sample_action):
        upsert_variance_item(sample_variance)
        upsert_action(sample_action)
        data = generate_excel_report("2026-Q1", 1_000_000.0, 1_150_000.0)
        assert data is not None
        assert len(data) > 0
        # Check it's a valid zip (xlsx = zip)
        assert data[:2] == b"PK"

    def test_excel_sheets_present(self, sample_variance, sample_action):
        import io, openpyxl
        upsert_variance_item(sample_variance)
        upsert_action(sample_action)
        data = generate_excel_report("2026-Q1", 1_000_000.0, 1_150_000.0)
        wb = openpyxl.load_workbook(io.BytesIO(data))
        expected = [
            "Executive Summary", "Complete Variance Results",
            "Final Variance Explanations", "Management Actions",
            "Email Correspondence", "Transaction Evidence",
            "Audit Log", "Validation Warnings",
        ]
        for name in expected:
            assert name in wb.sheetnames, f"Missing sheet: {name}"


# ─── Duplicate Prevention Tests ──────────────────────────────────────────────

class TestDuplicatePrevention:
    def test_no_duplicate_responses(self, sample_action):
        upsert_action(sample_action)
        resp1 = BusinessResponseRecord(
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            respondent="John",
            original_response="Response 1",
        )
        rid1 = upsert_business_response(resp1)

        # Upsert with same action_id but new content → uses same PK, updates existing record
        resp2 = BusinessResponseRecord(
            response_id=rid1,   # ← same PK means UPDATE, not INSERT
            action_id=sample_action.action_id,
            variance_id=sample_action.variance_id,
            respondent="John Updated",
            original_response="Response 2 (updated)",
        )
        rid2 = upsert_business_response(resp2)
        assert rid2 == rid1  # Same PK returned

        all_resp = get_response_for_action(sample_action.action_id)
        assert all_resp.respondent == "John Updated"
        assert all_resp.original_response == "Response 2 (updated)"

        # Only one response for this action
        from src.database import get_all_responses
        all_responses = get_all_responses()
        matching = [r for r in all_responses if r.action_id == sample_action.action_id]
        assert len(matching) == 1
