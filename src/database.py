"""
SQLite persistence layer for the management action workflow.

Handles all database operations for variance items, management actions,
email records, business responses, finance explanations, and audit logs.
"""
import sqlite3
import os
from datetime import datetime, timezone
from typing import Optional, List, Any
from contextlib import contextmanager

from src.schemas_workflow import (
    VarianceItemRecord,
    ManagementActionRecord,
    EmailRecord,
    BusinessResponseRecord,
    FinanceExplanationRecord,
    AuditLogRecord,
)


DB_PATH = os.environ.get("WORKFLOW_DB_PATH", "data/workflow.db")


@contextmanager
def _get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with _get_conn() as conn:
        cur = conn.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS variance_items (
                variance_id      TEXT PRIMARY KEY,
                period           TEXT NOT NULL,
                department       TEXT NOT NULL,
                project_id       TEXT,
                project_name     TEXT,
                cost_center      TEXT,
                account_code     TEXT,
                account_name     TEXT,
                variance_category TEXT,
                budget_amount    REAL DEFAULT 0,
                actual_amount    REAL DEFAULT 0,
                variance_amount  REAL DEFAULT 0,
                variance_pct     REAL DEFAULT 0,
                direction        TEXT DEFAULT 'N/A',
                materiality      TEXT DEFAULT 'N/A',
                pattern          TEXT DEFAULT 'N/A',
                ai_confidence    REAL DEFAULT 0,
                reconciliation_status TEXT DEFAULT 'N/A',
                created_at       TEXT,
                updated_at       TEXT
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS management_actions (
                action_id        TEXT PRIMARY KEY,
                variance_id      TEXT NOT NULL,
                owner_name       TEXT DEFAULT 'TBD',
                owner_email      TEXT DEFAULT '',
                due_date         TEXT,
                action_status    TEXT DEFAULT 'Action Required',
                workflow_status  TEXT DEFAULT 'Draft',
                forecast_impact  TEXT DEFAULT '',
                action_description TEXT DEFAULT '',
                reminder_count   INTEGER DEFAULT 0,
                last_reminder_at TEXT,
                created_at       TEXT,
                updated_at       TEXT,
                closed_at        TEXT,
                FOREIGN KEY (variance_id) REFERENCES variance_items(variance_id)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS email_records (
                email_record_id  INTEGER PRIMARY KEY AUTOINCREMENT,
                action_id        TEXT NOT NULL,
                variance_id      TEXT NOT NULL,
                gmail_message_id TEXT,
                gmail_thread_id  TEXT,
                sender           TEXT DEFAULT '',
                recipient        TEXT DEFAULT '',
                cc               TEXT DEFAULT '',
                subject          TEXT DEFAULT '',
                email_body       TEXT DEFAULT '',
                sent_at          TEXT,
                response_received_at TEXT,
                status           TEXT DEFAULT 'Draft',
                FOREIGN KEY (action_id) REFERENCES management_actions(action_id)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS business_responses (
                response_id      INTEGER PRIMARY KEY AUTOINCREMENT,
                action_id        TEXT NOT NULL,
                variance_id      TEXT NOT NULL,
                respondent       TEXT DEFAULT '',
                original_response TEXT DEFAULT '',
                ai_response_summary TEXT DEFAULT '',
                ai_extracted_root_cause TEXT DEFAULT '',
                ai_extracted_classification TEXT DEFAULT '',
                ai_extracted_forecast_impact TEXT DEFAULT '',
                ai_extracted_recurring_amount REAL DEFAULT 0,
                ai_extracted_timing_amount   REAL DEFAULT 0,
                ai_extracted_one_time_amount  REAL DEFAULT 0,
                unresolved_questions TEXT DEFAULT '',
                response_date   TEXT,
                gmail_message_id TEXT,
                gmail_thread_id  TEXT,
                FOREIGN KEY (action_id) REFERENCES management_actions(action_id)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS finance_explanations (
                explanation_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                action_id       TEXT NOT NULL,
                variance_id     TEXT NOT NULL,
                version_number  INTEGER DEFAULT 1,
                final_root_cause TEXT DEFAULT '',
                final_explanation TEXT DEFAULT '',
                final_classification TEXT DEFAULT '',
                recurring_amount REAL DEFAULT 0,
                timing_amount    REAL DEFAULT 0,
                one_time_amount  REAL DEFAULT 0,
                unexplained_amount REAL DEFAULT 0,
                forecast_impact  TEXT DEFAULT '',
                management_action TEXT DEFAULT '',
                finance_comment  TEXT DEFAULT '',
                approved_by      TEXT DEFAULT '',
                approved_at      TEXT,
                created_at       TEXT,
                FOREIGN KEY (action_id) REFERENCES management_actions(action_id)
            )
        """)

        cur.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                audit_id     INTEGER PRIMARY KEY AUTOINCREMENT,
                entity_type  TEXT NOT NULL,
                entity_id    TEXT NOT NULL,
                action       TEXT NOT NULL,
                old_value    TEXT DEFAULT '',
                new_value    TEXT DEFAULT '',
                changed_by   TEXT DEFAULT 'Finance',
                changed_at   TEXT
            )
        """)

        # Indexes
        cur.execute("CREATE INDEX IF NOT EXISTS idx_actions_variance ON management_actions(variance_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_actions_workflow ON management_actions(workflow_status)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_email_action ON email_records(action_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_email_thread ON email_records(gmail_thread_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_responses_action ON business_responses(action_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_finance_action ON finance_explanations(action_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity_type, entity_id)")


# ─── Variance Items ─────────────────────────────────────────────────────────

def upsert_variance_item(item: VarianceItemRecord) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO variance_items (
                variance_id, period, department, project_id, project_name,
                cost_center, account_code, account_name, variance_category,
                budget_amount, actual_amount, variance_amount, variance_pct,
                direction, materiality, pattern, ai_confidence,
                reconciliation_status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(variance_id) DO UPDATE SET
                project_name=excluded.project_name,
                cost_center=excluded.cost_center,
                account_code=excluded.account_code,
                account_name=excluded.account_name,
                variance_category=excluded.variance_category,
                budget_amount=excluded.budget_amount,
                actual_amount=excluded.actual_amount,
                variance_amount=excluded.variance_amount,
                variance_pct=excluded.variance_pct,
                direction=excluded.direction,
                materiality=excluded.materiality,
                pattern=excluded.pattern,
                ai_confidence=excluded.ai_confidence,
                reconciliation_status=excluded.reconciliation_status,
                updated_at=excluded.updated_at
        """, (
            item.variance_id, item.period, item.department, item.project_id,
            item.project_name, item.cost_center, item.account_code,
            item.account_name, item.variance_category,
            item.budget_amount, item.actual_amount, item.variance_amount,
            item.variance_pct, item.direction, item.materiality, item.pattern,
            item.ai_confidence, item.reconciliation_status,
            item.created_at or now, now,
        ))


def get_variance_item(variance_id: str) -> Optional[VarianceItemRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM variance_items WHERE variance_id=?", (variance_id,))
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_variance_item(row)


def get_all_variance_items() -> List[VarianceItemRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM variance_items ORDER BY updated_at DESC")
        return [_row_to_variance_item(r) for r in cur.fetchall()]


# ─── Management Actions ──────────────────────────────────────────────────────

def upsert_action(action: ManagementActionRecord) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO management_actions (
                action_id, variance_id, owner_name, owner_email, due_date,
                action_status, workflow_status, forecast_impact, action_description,
                reminder_count, last_reminder_at, created_at, updated_at, closed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(action_id) DO UPDATE SET
                owner_name=excluded.owner_name,
                owner_email=excluded.owner_email,
                due_date=excluded.due_date,
                action_status=excluded.action_status,
                workflow_status=excluded.workflow_status,
                forecast_impact=excluded.forecast_impact,
                action_description=excluded.action_description,
                reminder_count=excluded.reminder_count,
                last_reminder_at=excluded.last_reminder_at,
                updated_at=excluded.updated_at,
                closed_at=excluded.closed_at
        """, (
            action.action_id, action.variance_id, action.owner_name,
            action.owner_email, action.due_date, action.action_status,
            action.workflow_status, action.forecast_impact,
            action.action_description, action.reminder_count,
            action.last_reminder_at, action.created_at or now, now,
            action.closed_at,
        ))


def get_action(action_id: str) -> Optional[ManagementActionRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM management_actions WHERE action_id=?", (action_id,))
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_action(row)


def get_all_actions() -> List[ManagementActionRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM management_actions ORDER BY updated_at DESC")
        return [_row_to_action(r) for r in cur.fetchall()]


def get_actions_for_variance(variance_id: str) -> List[ManagementActionRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM management_actions WHERE variance_id=? ORDER BY created_at",
            (variance_id,),
        )
        return [_row_to_action(r) for r in cur.fetchall()]


def update_action_field(action_id: str, field: str, value: Any) -> None:
    now = datetime.now(timezone.utc).isoformat()
    allowed = {
        "owner_name", "owner_email", "due_date", "action_status",
        "workflow_status", "forecast_impact", "action_description",
        "reminder_count", "last_reminder_at", "closed_at",
    }
    if field not in allowed:
        raise ValueError(f"Field '{field}' is not updatable.")
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE management_actions SET {field}=?, updated_at=? WHERE action_id=?",
            (value, now, action_id),
        )


# ─── Email Records ───────────────────────────────────────────────────────────

def upsert_email_record(record: EmailRecord) -> int:
    with _get_conn() as conn:
        cur = conn.cursor()
        if record.email_record_id:
            cur.execute("""
                UPDATE email_records SET
                    gmail_message_id = ?,
                    gmail_thread_id = ?,
                    sender = ?,
                    recipient = ?,
                    cc = ?,
                    subject = ?,
                    email_body = ?,
                    sent_at = ?,
                    response_received_at = ?,
                    status = ?
                WHERE email_record_id = ?
            """, (
                record.gmail_message_id, record.gmail_thread_id,
                record.sender, record.recipient, record.cc,
                record.subject, record.email_body,
                record.sent_at, record.response_received_at, record.status,
                record.email_record_id,
            ))
            return record.email_record_id
        else:
            cur.execute("""
                INSERT INTO email_records (
                    action_id, variance_id, gmail_message_id, gmail_thread_id,
                    sender, recipient, cc, subject, email_body,
                    sent_at, response_received_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                record.action_id, record.variance_id,
                record.gmail_message_id, record.gmail_thread_id,
                record.sender, record.recipient, record.cc,
                record.subject, record.email_body,
                record.sent_at, record.response_received_at, record.status,
            ))
            return cur.lastrowid


def get_latest_email_for_action(action_id: str) -> Optional[EmailRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM email_records WHERE action_id=? ORDER BY email_record_id DESC LIMIT 1",
            (action_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_email(row)


def get_email_thread(thread_id: str) -> List[EmailRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM email_records WHERE gmail_thread_id=? ORDER BY sent_at ASC",
            (thread_id,),
        )
        return [_row_to_email(r) for r in cur.fetchall()]


def get_all_email_records() -> List[EmailRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM email_records ORDER BY email_record_id DESC")
        return [_row_to_email(r) for r in cur.fetchall()]


# ─── Business Responses ──────────────────────────────────────────────────────

def upsert_business_response(record: BusinessResponseRecord) -> int:
    with _get_conn() as conn:
        cur = conn.cursor()
        if record.response_id:
            cur.execute("""
                UPDATE business_responses SET
                    respondent = ?,
                    original_response = ?,
                    ai_response_summary = ?,
                    ai_extracted_root_cause = ?,
                    ai_extracted_classification = ?,
                    ai_extracted_forecast_impact = ?,
                    ai_extracted_recurring_amount = ?,
                    ai_extracted_timing_amount = ?,
                    ai_extracted_one_time_amount = ?,
                    unresolved_questions = ?,
                    response_date = ?,
                    gmail_message_id = ?,
                    gmail_thread_id = ?
                WHERE response_id = ?
            """, (
                record.respondent, record.original_response,
                record.ai_response_summary, record.ai_extracted_root_cause,
                record.ai_extracted_classification, record.ai_extracted_forecast_impact,
                record.ai_extracted_recurring_amount, record.ai_extracted_timing_amount,
                record.ai_extracted_one_time_amount, record.unresolved_questions,
                record.response_date, record.gmail_message_id, record.gmail_thread_id,
                record.response_id,
            ))
            return record.response_id
        else:
            cur.execute("""
                INSERT INTO business_responses (
                    action_id, variance_id, respondent, original_response,
                    ai_response_summary, ai_extracted_root_cause,
                    ai_extracted_classification, ai_extracted_forecast_impact,
                    ai_extracted_recurring_amount, ai_extracted_timing_amount,
                    ai_extracted_one_time_amount, unresolved_questions,
                    response_date, gmail_message_id, gmail_thread_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                record.action_id, record.variance_id, record.respondent,
                record.original_response, record.ai_response_summary,
                record.ai_extracted_root_cause, record.ai_extracted_classification,
                record.ai_extracted_forecast_impact,
                record.ai_extracted_recurring_amount,
                record.ai_extracted_timing_amount,
                record.ai_extracted_one_time_amount,
                record.unresolved_questions, record.response_date,
                record.gmail_message_id, record.gmail_thread_id,
            ))
            return cur.lastrowid


def get_response_for_action(action_id: str) -> Optional[BusinessResponseRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM business_responses WHERE action_id=? ORDER BY response_id DESC LIMIT 1",
            (action_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_response(row)


def get_all_responses() -> List[BusinessResponseRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM business_responses ORDER BY response_id DESC")
        return [_row_to_response(r) for r in cur.fetchall()]


# ─── Finance Explanations ────────────────────────────────────────────────────

def upsert_finance_explanation(record: FinanceExplanationRecord) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with _get_conn() as conn:
        cur = conn.cursor()
        if record.explanation_id:
            cur.execute("""
                UPDATE finance_explanations SET
                    final_root_cause = ?,
                    final_explanation = ?,
                    final_classification = ?,
                    recurring_amount = ?,
                    timing_amount = ?,
                    one_time_amount = ?,
                    unexplained_amount = ?,
                    forecast_impact = ?,
                    management_action = ?,
                    finance_comment = ?,
                    approved_by = ?,
                    approved_at = ?
                WHERE explanation_id = ?
            """, (
                record.final_root_cause, record.final_explanation,
                record.final_classification, record.recurring_amount,
                record.timing_amount, record.one_time_amount,
                record.unexplained_amount, record.forecast_impact,
                record.management_action, record.finance_comment,
                record.approved_by, record.approved_at,
                record.explanation_id,
            ))
            return record.explanation_id
        else:
            cur.execute("""
                INSERT INTO finance_explanations (
                    action_id, variance_id, version_number,
                    final_root_cause, final_explanation, final_classification,
                    recurring_amount, timing_amount, one_time_amount,
                    unexplained_amount, forecast_impact, management_action,
                    finance_comment, approved_by, approved_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                record.action_id, record.variance_id, record.version_number,
                record.final_root_cause, record.final_explanation,
                record.final_classification, record.recurring_amount,
                record.timing_amount, record.one_time_amount,
                record.unexplained_amount, record.forecast_impact,
                record.management_action, record.finance_comment,
                record.approved_by, record.approved_at, now,
            ))
            return cur.lastrowid


def get_latest_explanation_for_action(action_id: str) -> Optional[FinanceExplanationRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM finance_explanations WHERE action_id=? ORDER BY version_number DESC LIMIT 1",
            (action_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        return _row_to_finance(row)


def get_all_explanations_for_action(action_id: str) -> List[FinanceExplanationRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM finance_explanations WHERE action_id=? ORDER BY version_number DESC",
            (action_id,),
        )
        return [_row_to_finance(r) for r in cur.fetchall()]


def get_next_version_number(action_id: str) -> int:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT MAX(version_number) FROM finance_explanations WHERE action_id=?",
            (action_id,),
        )
        row = cur.fetchone()
        return (row[0] or 0) + 1


# ─── Audit Log ───────────────────────────────────────────────────────────────

def insert_audit(entity_type: str, entity_id: str, action: str,
                 old_value: str = "", new_value: str = "",
                 changed_by: str = "Finance") -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO audit_log (entity_type, entity_id, action, old_value, new_value, changed_by, changed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (entity_type, entity_id, action, old_value, new_value, changed_by, now))


def get_audit_for_entity(entity_type: str, entity_id: str) -> List[AuditLogRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM audit_log WHERE entity_type=? AND entity_id=? ORDER BY changed_at DESC",
            (entity_type, entity_id),
        )
        return [_row_to_audit(r) for r in cur.fetchall()]


def get_all_audit_logs(limit: int = 500) -> List[AuditLogRecord]:
    with _get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM audit_log ORDER BY changed_at DESC LIMIT ?",
            (limit,),
        )
        return [_row_to_audit(r) for r in cur.fetchall()]


# ─── Row Mappers ──────────────────────────────────────────────────────────────

def _row_to_variance_item(row: sqlite3.Row) -> VarianceItemRecord:
    return VarianceItemRecord(
        variance_id=str(row["variance_id"]),
        period=str(row["period"]),
        department=str(row["department"]),
        project_id=row["project_id"],
        project_name=row["project_name"],
        cost_center=row["cost_center"],
        account_code=row["account_code"],
        account_name=row["account_name"],
        variance_category=row["variance_category"],
        budget_amount=float(row["budget_amount"] or 0),
        actual_amount=float(row["actual_amount"] or 0),
        variance_amount=float(row["variance_amount"] or 0),
        variance_pct=float(row["variance_pct"] or 0),
        direction=str(row["direction"] or "N/A"),
        materiality=str(row["materiality"] or "N/A"),
        pattern=str(row["pattern"] or "N/A"),
        ai_confidence=float(row["ai_confidence"] or 0),
        reconciliation_status=str(row["reconciliation_status"] or "N/A"),
        created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
        updated_at=datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else None,
    )


def _row_to_action(row: sqlite3.Row) -> ManagementActionRecord:
    return ManagementActionRecord(
        action_id=str(row["action_id"]),
        variance_id=str(row["variance_id"]),
        owner_name=str(row["owner_name"] or "TBD"),
        owner_email=str(row["owner_email"] or ""),
        due_date=row["due_date"],
        action_status=str(row["action_status"] or "Action Required"),
        workflow_status=str(row["workflow_status"] or "Draft"),
        forecast_impact=str(row["forecast_impact"] or ""),
        action_description=str(row["action_description"] or ""),
        reminder_count=int(row["reminder_count"] or 0),
        last_reminder_at=datetime.fromisoformat(row["last_reminder_at"]) if row["last_reminder_at"] else None,
        created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
        updated_at=datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else None,
        closed_at=datetime.fromisoformat(row["closed_at"]) if row["closed_at"] else None,
    )


def _email_to_tuple(r: EmailRecord):
    return (
        r.email_record_id, r.action_id, r.variance_id,
        r.gmail_message_id, r.gmail_thread_id,
        r.sender, r.recipient, r.cc, r.subject, r.email_body,
        r.sent_at, r.response_received_at, r.status,
    )


def _row_to_email(row: sqlite3.Row) -> EmailRecord:
    return EmailRecord(
        email_record_id=int(row["email_record_id"]) if row["email_record_id"] else None,
        action_id=str(row["action_id"]),
        variance_id=str(row["variance_id"]),
        gmail_message_id=row["gmail_message_id"],
        gmail_thread_id=row["gmail_thread_id"],
        sender=str(row["sender"] or ""),
        recipient=str(row["recipient"] or ""),
        cc=str(row["cc"] or ""),
        subject=str(row["subject"] or ""),
        email_body=str(row["email_body"] or ""),
        sent_at=datetime.fromisoformat(row["sent_at"]) if row["sent_at"] else None,
        response_received_at=datetime.fromisoformat(row["response_received_at"]) if row["response_received_at"] else None,
        status=str(row["status"] or "Draft"),
    )


def _response_to_tuple(r: BusinessResponseRecord):
    return (
        r.response_id, r.action_id, r.variance_id, r.respondent,
        r.original_response, r.ai_response_summary,
        r.ai_extracted_root_cause, r.ai_extracted_classification,
        r.ai_extracted_forecast_impact, r.ai_extracted_recurring_amount,
        r.ai_extracted_timing_amount, r.ai_extracted_one_time_amount,
        r.unresolved_questions, r.response_date,
        r.gmail_message_id, r.gmail_thread_id,
    )


def _row_to_response(row: sqlite3.Row) -> BusinessResponseRecord:
    return BusinessResponseRecord(
        response_id=int(row["response_id"]) if row["response_id"] else None,
        action_id=str(row["action_id"]),
        variance_id=str(row["variance_id"]),
        respondent=str(row["respondent"] or ""),
        original_response=str(row["original_response"] or ""),
        ai_response_summary=str(row["ai_response_summary"] or ""),
        ai_extracted_root_cause=str(row["ai_extracted_root_cause"] or ""),
        ai_extracted_classification=str(row["ai_extracted_classification"] or ""),
        ai_extracted_forecast_impact=str(row["ai_extracted_forecast_impact"] or ""),
        ai_extracted_recurring_amount=float(row["ai_extracted_recurring_amount"] or 0),
        ai_extracted_timing_amount=float(row["ai_extracted_timing_amount"] or 0),
        ai_extracted_one_time_amount=float(row["ai_extracted_one_time_amount"] or 0),
        unresolved_questions=str(row["unresolved_questions"] or ""),
        response_date=datetime.fromisoformat(row["response_date"]) if row["response_date"] else None,
        gmail_message_id=row["gmail_message_id"],
        gmail_thread_id=row["gmail_thread_id"],
    )


def _finance_to_tuple(r: FinanceExplanationRecord):
    return (
        r.explanation_id, r.action_id, r.variance_id, r.version_number,
        r.final_root_cause, r.final_explanation, r.final_classification,
        r.recurring_amount, r.timing_amount, r.one_time_amount,
        r.unexplained_amount, r.forecast_impact, r.management_action,
        r.finance_comment, r.approved_by, r.approved_at,
    )


def _row_to_finance(row: sqlite3.Row) -> FinanceExplanationRecord:
    return FinanceExplanationRecord(
        explanation_id=int(row["explanation_id"]) if row["explanation_id"] else None,
        action_id=str(row["action_id"]),
        variance_id=str(row["variance_id"]),
        version_number=int(row["version_number"] or 1),
        final_root_cause=str(row["final_root_cause"] or ""),
        final_explanation=str(row["final_explanation"] or ""),
        final_classification=str(row["final_classification"] or ""),
        recurring_amount=float(row["recurring_amount"] or 0),
        timing_amount=float(row["timing_amount"] or 0),
        one_time_amount=float(row["one_time_amount"] or 0),
        unexplained_amount=float(row["unexplained_amount"] or 0),
        forecast_impact=str(row["forecast_impact"] or ""),
        management_action=str(row["management_action"] or ""),
        finance_comment=str(row["finance_comment"] or ""),
        approved_by=str(row["approved_by"] or ""),
        approved_at=datetime.fromisoformat(row["approved_at"]) if row["approved_at"] else None,
        created_at=datetime.fromisoformat(row["created_at"]) if row["created_at"] else None,
    )


def _row_to_audit(row: sqlite3.Row) -> AuditLogRecord:
    return AuditLogRecord(
        audit_id=int(row["audit_id"]) if row["audit_id"] else None,
        entity_type=str(row["entity_type"]),
        entity_id=str(row["entity_id"]),
        action=str(row["action"]),
        old_value=str(row["old_value"] or ""),
        new_value=str(row["new_value"] or ""),
        changed_by=str(row["changed_by"] or "Finance"),
        changed_at=datetime.fromisoformat(row["changed_at"]) if row["changed_at"] else None,
    )
