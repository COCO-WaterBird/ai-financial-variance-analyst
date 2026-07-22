"""
Management Actions UI — Tab 5 reimplementation.

Provides:
- KPI cards (top-level summary)
- Filter panel
- Action Queue table
- Action Detail workspace (Variance Summary, AI Analysis,
  Email Follow-up, Business Response, Finance Final Review, Version History)
"""
from __future__ import annotations

import os
import streamlit as st
import pandas as pd
from datetime import datetime, date, timezone
from typing import Optional

from src.database import (
    init_db,
    upsert_variance_item,
    upsert_action,
    get_all_actions,
    get_action,
    upsert_email_record,
    get_latest_email_for_action,
    upsert_business_response,
    get_response_for_action,
    upsert_finance_explanation,
    get_latest_explanation_for_action,
    get_all_explanations_for_action,
    get_audit_for_entity,
    insert_audit,
)
from src.schemas_workflow import (
    ManagementActionRecord,
    VarianceItemRecord,
    EmailRecord,
    BusinessResponseRecord,
    FinanceExplanationRecord,
)
from src.workflow_service import (
    ACTION_STATUSES,
    WORKFLOW_STATUSES,
    compute_workflow_status,
    transition_action,
    save_email_draft,
    approve_email_and_send,
    save_business_response,
    save_finance_draft,
    approve_final_explanation,
    validate_close_conditions,
    increment_reminder,
)
from src.variance_validation import (
    reconcile_variance,
    get_validation_summary,
)
from src.id_generator import generate_variance_id, generate_action_id
from src.ai_response_parser import parse_response_with_ai, auto_fill_response_fields


# ─── Session State Init ────────────────────────────────────────────────────────

def _init_state():
    defaults = {
        "ma_selected_action_id": None,
        "ma_kpis_refresh": 0,
        "ma_action_created": set(),
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ─── KPI Cards ────────────────────────────────────────────────────────────────

def _kpi_cards(actions: list[ManagementActionRecord]):
    def _count(predicate):
        return sum(1 for a in actions if predicate(a))

    col1, col2, col3, col4, col5, col6 = st.columns(6)

    kpis = [
        (col1, "Total Actions", len(actions), "📋"),
        (col2, "Action Required",
         _count(lambda a: compute_workflow_status(a) in ("Draft", "Finance Review")),
         "🔴"),
        (col3, "Awaiting Response",
         _count(lambda a: compute_workflow_status(a) == "Awaiting Response"),
         "🟡"),
        (col4, "Response Received",
         _count(lambda a: compute_workflow_status(a) == "Response Received"),
         "🟢"),
        (col5, "Overdue",
         _count(lambda a: compute_workflow_status(a) == "Overdue"),
         "⚠️"),
        (col6, "Closed",
         _count(lambda a: compute_workflow_status(a) == "Closed"),
         "✅"),
    ]
    for col, label, value, icon in kpis:
        with col:
            st.metric(label=f"{icon} {label}", value=value)


# ─── Action Queue ─────────────────────────────────────────────────────────────

def _action_queue(actions: list[ManagementActionRecord]) -> Optional[str]:
    st.markdown("### Action Queue")
    st.markdown("---")

    if not actions:
        st.info("No management actions found. Actions are created when AI analysis identifies a management action for a variance item.")
        return None

    rows = []
    for a in actions:
        actual_status = compute_workflow_status(a)
        rows.append({
            "Action ID": a.action_id,
            "Variance ID": a.variance_id,
            "Variance Item": a.action_description[:50] + ("..." if len(a.action_description) > 50 else ""),
            "Owner": a.owner_name,
            "Owner Email": a.owner_email,
            "Due Date": a.due_date or "—",
            "Workflow Status": actual_status,
            "Action Status": a.action_status,
            "Forecast Impact": a.forecast_impact or "—",
            "Reminders": a.reminder_count,
            "Last Updated": a.updated_at.strftime("%b %d, %Y") if a.updated_at else "—",
        })

    df = pd.DataFrame(rows)

    # ── Filters ──────────────────────────────────────────────────────────────
    f1, f2, f3, f4 = st.columns(4)
    with f1:
        wf_filter = st.multiselect(
            "Workflow Status", WORKFLOW_STATUSES,
            default=[],
            key="ma_wf_filter",
        )
    with f2:
        as_filter = st.multiselect(
            "Action Status", ACTION_STATUSES,
            default=[],
            key="ma_as_filter",
        )
    with f3:
        owner_filter = st.multiselect(
            "Owner",
            sorted(set(a.owner_name for a in actions if a.owner_name not in ("TBD", ""))),
            default=[],
            key="ma_owner_filter",
        )
    with f4:
        direction_filter = st.multiselect(
            "Direction",
            ["Unfavorable", "Favorable"],
            default=[],
            key="ma_dir_filter",
        )

    # Apply filters
    filtered = df.copy()
    if wf_filter:
        filtered = filtered[filtered["Workflow Status"].isin(wf_filter)]
    if as_filter:
        filtered = filtered[filtered["Action Status"].isin(as_filter)]
    if owner_filter:
        filtered = filtered[filtered["Owner"].isin(owner_filter)]

    st.dataframe(
        filtered,
        hide_index=True,
        use_container_width=True,
        height=300,
    )

    # ── Selection ─────────────────────────────────────────────────────────────
    st.markdown("**Select an action to open the detail workspace**")
    selected_id = st.selectbox(
        "Action ID",
        [""] + filtered["Action ID"].tolist(),
        index=0,
        key="ma_select_action",
    )
    return selected_id if selected_id else None


# ─── Action Detail Workspace ──────────────────────────────────────────────────

def _section_header(title: str, icon: str = "##"):
    st.markdown(f"{icon} {title}")
    st.markdown("---")


def _action_detail_workspace(
    action_id: str,
    ai_explanation: Optional[dict] = None,
    openai_client=None,
    period: str = "",
    total_budget: float = 0.0,
    total_actual: float = 0.0,
):
    action = get_action(action_id)
    if not action:
        st.error("Action not found.")
        return

    # Refresh overdue status
    actual_wf_status = compute_workflow_status(action)

    var_record = None
    try:
        from src.database import get_variance_item
        var_record = get_variance_item(action.variance_id)
    except Exception:
        pass

    email_record = get_latest_email_for_action(action_id)
    response_record = get_response_for_action(action_id)
    fin_exp = get_latest_explanation_for_action(action_id)
    all_versions = get_all_explanations_for_action(action_id)
    audit_logs = get_audit_for_entity("management_action", action_id)

    tab_names = [
        "A. Variance Summary",
        "B. AI Preliminary Analysis",
        "C. Email Follow-up",
        "D. Business Owner Response",
        "E. Finance Final Review",
        "F. Version History",
    ]
    tabs = st.tabs(tab_names)

    # ── Tab A: Variance Summary ───────────────────────────────────────────
    with tabs[0]:
        _render_variance_summary(action, var_record, ai_explanation)

    # ── Tab B: AI Preliminary Analysis (read-only) ─────────────────────────
    with tabs[1]:
        _render_ai_analysis(action, ai_explanation)

    # ── Tab C: Email Follow-up ─────────────────────────────────────────────
    with tabs[2]:
        _render_email_tab(
            action, email_record,
            action_id, action.variance_id,
            actual_wf_status, openai_client,
        )

    # ── Tab D: Business Owner Response ────────────────────────────────────
    with tabs[3]:
        _render_response_tab(
            action, response_record,
            action_id, action.variance_id,
            actual_wf_status, openai_client,
        )

    # ── Tab E: Finance Final Review ────────────────────────────────────────
    with tabs[4]:
        _render_finance_tab(
            action, var_record, fin_exp,
            action_id, action.variance_id,
            actual_wf_status,
            period, total_budget, total_actual,
        )

    # ── Tab F: Version History ─────────────────────────────────────────────
    with tabs[5]:
        _render_version_history(action_id, all_versions, audit_logs)


# ─── Tab A ───────────────────────────────────────────────────────────────────

def _render_variance_summary(
    action: ManagementActionRecord,
    var: Optional[VarianceItemRecord],
    ai_exp: Optional[dict],
):
    st.markdown("#### Variance Summary")

    col1, col2 = st.columns([1, 2])
    with col1:
        fields = [
            ("Action ID", action.action_id),
            ("Variance ID", action.variance_id),
            ("Owner", action.owner_name),
            ("Owner Email", action.owner_email),
            ("Due Date", action.due_date or "—"),
            ("Workflow Status", compute_workflow_status(action)),
            ("Action Status", action.action_status),
        ]
        for label, value in fields:
            st.markdown(f"**{label}:** {value}")

    with col2:
        if var:
            var_fields = [
                ("Reporting Period", var.period),
                ("Department", var.department),
                ("Project ID", var.project_id or "—"),
                ("Project Name", var.project_name or "—"),
                ("Cost Center", var.cost_center or "—"),
                ("Account Code", var.account_code or "—"),
                ("Budget", f"${var.budget_amount:,.0f}"),
                ("Actual", f"${var.actual_amount:,.0f}"),
                ("Variance", f"${var.variance_amount:,.0f}"),
                ("Variance %", f"{var.variance_pct:.1f}%"),
                ("Direction", var.direction),
                ("Materiality", var.materiality),
                ("AI Confidence", f"{var.ai_confidence:.0f}%" if var.ai_confidence else "—"),
            ]
            for label, value in var_fields:
                st.markdown(f"**{label}:** {value}")
        else:
            st.info("Variance record not yet persisted to database.")


# ─── Tab B ────────────────────────────────────────────────────────────────────

def _render_ai_analysis(action: ManagementActionRecord, ai_exp: Optional[dict]):
    if not ai_exp:
        st.info("AI preliminary analysis is not available for this action. Run AI analysis on the Executive Overview tab first.")
        return

    exp = ai_exp.get("explanation")
    var = ai_exp.get("variance", {})

    st.markdown("#### AI Preliminary Analysis  *(read-only — never overwritten)*")

    if exp:
        st.markdown(f"**Root Cause:** {exp.business_explanation[:200]}...")

        if exp.variance_drivers:
            st.markdown("**Variance Bridge:**")
            bridge_rows = []
            for d in exp.variance_drivers:
                bridge_rows.append({
                    "Driver": d.driver_name,
                    "Impact ($)": f"${d.impact_amount:,.0f}",
                    "Direction": d.direction,
                    "Source": d.source_note or "—",
                })
            st.table(pd.DataFrame(bridge_rows))

        st.markdown(f"**Classification:** {'Recurring' if exp.is_recurring else 'Timing / One-time'}")
        st.markdown(f"**Recurring Impact:** ${exp.recurring_impact:,.0f}")
        st.markdown(f"**Timing Impact:** ${exp.timing_impact:,.0f}")
        st.markdown(f"**Unexplained:** ${exp.unexplained_variance:,.0f}")
        st.markdown(f"**Forecast Impact:** {exp.management_action.forecast_impact if exp.management_action else '—'}")
        st.markdown(f"**Recommended Action:** {exp.management_action.action_description if exp.management_action else '—'}")
        st.markdown(f"**AI Confidence:** {exp.confidence_score:.0f}%")

        if exp.evidence_sources:
            with st.expander("Evidence Sources"):
                for e in exp.evidence_sources:
                    st.markdown(f"- **{e.type}:** {e.reference} — {e.snippet}")
    else:
        st.info("No explanation object in AI analysis data.")


# ─── Tab C ────────────────────────────────────────────────────────────────────

def _render_email_tab(
    action: ManagementActionRecord,
    email: Optional[EmailRecord],
    action_id: str,
    variance_id: str,
    wf_status: str,
    openai_client,
):
    st.markdown("#### Email Follow-up")

    # Gmail not configured notice
    st.info("📧 **Email Integration:** Gmail sending is not configured in Phase 1. Copy the draft email and send it manually, or use the 'Paste Business Response' section after the owner replies.")

    # Load existing draft or build new one
    existing_subject = email.subject if email else ""
    existing_body = email.email_body if email else ""
    existing_recipient = email.recipient if email else action.owner_email
    existing_cc = email.cc if email else ""

    if not existing_subject and not existing_body:
        # Build template
        var = get_variance_item(variance_id) if variance_id else None
        var_amount_str = f"${abs(var.variance_amount):,.0f}" if var else "$—"
        var_dir = "Unfavorable" if (var and var.variance_amount > 0) else "Favorable"
        var_item = var.account_name if var else "—"
        existing_subject = f"Action Required: {var_item} Variance — {var.period if var else '—'} — {variance_id}"
        existing_body = _build_email_template(action, var)

    st.text_input("Recipient Name / Email", value=existing_recipient, key="ma_email_recipient")
    st.text_input("CC", value=existing_cc, key="ma_email_cc")
    st.text_input("Subject", value=existing_subject, key="ma_email_subject")
    email_body = st.text_area(
        "Email Body",
        value=existing_body,
        height=300,
        key="ma_email_body",
    )
    st.text_input("Due Date", value=action.due_date or "", key="ma_email_due_date")

    col_send, col_save, col_approve, col_reminder = st.columns(4)
    with col_save:
        if st.button("💾 Save Email Draft", use_container_width=True):
            recipient = st.session_state.get("ma_email_recipient", "")
            cc = st.session_state.get("ma_email_cc", "")
            subject = st.session_state.get("ma_email_subject", "")
            body = st.session_state.get("ma_email_body", "")
            due = st.session_state.get("ma_email_due_date", "")
            rid = save_email_draft(action_id, variance_id, recipient, cc, subject, body)
            upsert_action(ManagementActionRecord(
                action_id=action_id,
                variance_id=variance_id,
                owner_email=recipient,
                due_date=due,
                owner_name=action.owner_name,
                action_status=action.action_status,
                workflow_status=action.workflow_status,
            ))
            st.success(f"Draft saved (record {rid}).")
            st.rerun()

    with col_approve:
        wf_check = wf_status in ("Finance Review", "Draft")
        disabled = not wf_check
        if st.button("✅ Approve to Send", use_container_width=True, disabled=disabled):
            sender = os.getenv("FINANCE_SENDER_EMAIL", "fp&a@company.com")
            ok, msg = approve_email_and_send(action_id, sender)
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)

    with col_send:
        approved = email and email.status == "Approved to Send"
        if st.button("📤 Mark as Sent", use_container_width=True, disabled=not approved):
            upsert_email_record(EmailRecord(
                email_record_id=email.email_record_id if email else None,
                action_id=action_id,
                variance_id=variance_id,
                sender=email.sender if email else "",
                recipient=email.recipient if email else "",
                cc=email.cc if email else "",
                subject=email.subject if email else "",
                email_body=email.email_body if email else "",
                sent_at=datetime.utcnow(),
                status="Sent",
            ))
            transition_action(action_id, "Sent to Owner")
            st.success("Email marked as sent. Gmail sync not configured — manual send required in Phase 1.")
            st.rerun()

    with col_reminder:
        if st.button("🔔 Send Reminder", use_container_width=True):
            count = increment_reminder(action_id)
            st.success(f"Reminder {count} logged. Gmail sending not available in Phase 1.")
            st.rerun()

    if email and email.sent_at:
        st.caption(f"Last sent: {email.sent_at.strftime('%B %d, %Y %H:%M')} — Status: {email.status}")


def _build_email_template(action: ManagementActionRecord, var: Optional[VarianceItemRecord]) -> str:
    period = var.period if var else "—"
    var_item = var.account_name if var else action.action_description
    var_amount = f"${abs(var.variance_amount):,.0f}" if var else "$—"
    var_dir = "Unfavorable" if (var and var.variance_amount > 0) else "Favorable"
    owner = action.owner_name if action.owner_name != "TBD" else "[Owner Name]"
    due = action.due_date or "[Due Date]"
    var_id = action.variance_id
    act_id = action.action_id

    body = f"""Hi {owner},

As part of the {period} financial variance review, we identified a {var_dir} variance of {var_amount} for {var_item}.

Preliminary analysis has identified this variance for follow-up. Please help us understand the business drivers behind this variance.

Please confirm the following:

1. What were the primary business drivers?
2. Is the variance recurring, timing-related, or one-time?
3. Should the current forecast be updated?
4. What corrective or follow-up actions are required?
5. What is the expected financial impact in future periods?

Please respond by {due}.

Variance ID: {var_id}
Action ID: {act_id}

Thank you,
FP&A Team"""
    return body


# ─── Tab D ────────────────────────────────────────────────────────────────────

def _render_response_tab(
    action: ManagementActionRecord,
    response: Optional[BusinessResponseRecord],
    action_id: str,
    variance_id: str,
    wf_status: str,
    openai_client,
):
    st.markdown("#### Business Owner Response")

    st.markdown("**Original Response** *(read-only — never modified)*")

    if response and response.original_response:
        st.text_area(
            "Original Business Reply",
            value=response.original_response,
            height=200,
            disabled=True,
            key="ma_orig_response_display",
        )
        st.caption(
            f"Respondent: {response.respondent} | "
            f"Date: {response.response_date.strftime('%B %d, %Y') if response.response_date else '—'} | "
            f"Thread ID: {response.gmail_thread_id or '—'}"
        )
    else:
        st.info("No business response recorded yet.")

    st.markdown("---")
    st.markdown("**Paste Business Response** *(use this when Gmail is not configured)*")

    with st.form("paste_response_form"):
        resp_text = st.text_area(
            "Business Owner's Reply",
            height=200,
            key="ma_paste_response",
            placeholder="Paste the business owner's email reply here...",
        )
        resp_name = st.text_input("Respondent Name", key="ma_resp_name")
        resp_date = st.date_input("Response Date", value=date.today(), key="ma_resp_date")
        submitted = st.form_submit_button("💾 Save Response & Generate AI Summary")
        if submitted and resp_text.strip():
            saved_id = save_business_response(
                action_id=action_id,
                variance_id=variance_id,
                respondent=resp_name,
                original_response=resp_text,
                response_date=datetime.combine(resp_date, datetime.min.time()),
            )
            # AI parse
            if openai_client:
                try:
                    parsed = parse_response_with_ai(resp_text, openai_client)
                    from src.workflow_service import update_response_ai_summary
                    update_response_ai_summary(
                        action_id=action_id,
                        ai_summary=parsed.get("summary", ""),
                        ai_root_cause=parsed.get("root_cause", ""),
                        ai_classification=parsed.get("classification", ""),
                        ai_forecast_impact=parsed.get("forecast_impact", ""),
                        ai_recurring=parsed.get("recurring_amount", 0),
                        ai_timing=parsed.get("timing_amount", 0),
                        ai_one_time=parsed.get("one_time_amount", 0),
                        unresolved=parsed.get("unresolved_questions", ""),
                    )
                    st.success("Response saved and AI summary generated.")
                except Exception as e:
                    st.warning(f"Response saved but AI summary failed: {e}")
            else:
                st.success("Response saved (AI parsing skipped — no OpenAI client).")
            transition_action(action_id, "Response Received")
            st.rerun()

    # AI-extracted fields
    if response and response.original_response:
        st.markdown("---")
        st.markdown("**AI-Extracted Fields** *(Finance must confirm)*")
        ai_fields = [
            ("AI Response Summary", response.ai_response_summary),
            ("Root Cause", response.ai_extracted_root_cause),
            ("Classification", response.ai_extracted_classification),
            ("Forecast Impact", response.ai_extracted_forecast_impact),
            ("Recurring Amount", f"${response.ai_extracted_recurring_amount:,.0f}" if response.ai_extracted_recurring_amount else "—"),
            ("Timing Amount", f"${response.ai_extracted_timing_amount:,.0f}" if response.ai_extracted_timing_amount else "—"),
            ("One-time Amount", f"${response.ai_extracted_one_time_amount:,.0f}" if response.ai_extracted_one_time_amount else "—"),
            ("Unresolved Questions", response.unresolved_questions or "—"),
        ]
        for label, value in ai_fields:
            st.markdown(f"**{label}:** {value}")


# ─── Tab E ────────────────────────────────────────────────────────────────────

def _render_finance_tab(
    action: ManagementActionRecord,
    var: Optional[VarianceItemRecord],
    fin_exp: Optional[FinanceExplanationRecord],
    action_id: str,
    variance_id: str,
    wf_status: str,
    period: str = "",
    total_budget: float = 0.0,
    total_actual: float = 0.0,
):
    st.markdown("#### Finance Final Review")

    # Closure validation
    if var and fin_exp:
        can_close, warns = validate_close_conditions(
            action_id, var.variance_amount,
            fin_exp.recurring_amount, fin_exp.timing_amount,
            fin_exp.one_time_amount, fin_exp.unexplained_amount,
        )
        if warns:
            for w in warns:
                if "required" in w.lower() or "reconciliation" in w.lower():
                    st.error(f"⚠️ {w}")
                else:
                    st.warning(f"⚠️ {w}")
        if can_close:
            st.success("✅ All closure conditions satisfied.")

    # Pre-fill from AI or response
    default_root = fin_exp.final_root_cause if fin_exp else ""
    default_exp = fin_exp.final_explanation if fin_exp else ""
    default_class = fin_exp.final_classification if fin_exp else ""
    default_rec = fin_exp.recurring_amount if fin_exp else 0.0
    default_tim = fin_exp.timing_amount if fin_exp else 0.0
    default_ot = fin_exp.one_time_amount if fin_exp else 0.0
    default_unexpl = fin_exp.unexplained_amount if fin_exp else 0.0
    default_fi = fin_exp.forecast_impact if fin_exp else ""
    default_ma = fin_exp.management_action if fin_exp else ""
    default_comment = fin_exp.finance_comment if fin_exp else ""

    with st.form("finance_form"):
        st.markdown("**Final Explanation Fields**")
        final_root = st.text_input("Final Root Cause", value=default_root, key="ma_fin_root")
        final_exp = st.text_area("Final Business Explanation", value=default_exp, height=120, key="ma_fin_exp")
        final_class = st.selectbox(
            "Final Classification",
            ["", "Recurring", "Timing / One-time", "Mixed", "Unresolved"],
            index=["", "Recurring", "Timing / One-time", "Mixed", "Unresolved"].index(default_class)
            if default_class in ["", "Recurring", "Timing / One-time", "Mixed", "Unresolved"] else 0,
            key="ma_fin_class",
        )
        r1, r2, r3, r4 = st.columns(4)
        with r1:
            rec_amt = st.number_input("Recurring Amount ($)", value=default_rec, format="%.2f", key="ma_rec_amt")
        with r2:
            tim_amt = st.number_input("Timing Amount ($)", value=default_tim, format="%.2f", key="ma_tim_amt")
        with r3:
            ot_amt = st.number_input("One-time Amount ($)", value=default_ot, format="%.2f", key="ma_ot_amt")
        with r4:
            unexpl_amt = st.number_input("Unexplained Amount ($)", value=default_unexpl, format="%.2f", key="ma_unexpl_amt")
        final_fi = st.text_input("Final Forecast Impact", value=default_fi, key="ma_fi")
        final_ma = st.text_area("Final Management Action", value=default_ma, height=60, key="ma_ma")
        fin_comment = st.text_area("Finance Comment", value=default_comment, height=60, key="ma_fin_comment")

        # Reconciliation status
        if var:
            status, gap, tol = reconcile_variance(
                var.variance_amount, rec_amt, tim_amt, ot_amt, unexpl_amt
            )
            if status == "Reconciled":
                st.success(f"Reconciliation: {status}")
            elif status == "Within Tolerance":
                st.info(f"Reconciliation: {status} (gap ${gap:,.0f} ≤ ${tol:,.0f})")
            elif status == "Partially Explained":
                st.warning(f"Reconciliation: {status} (gap ${gap:,.0f})")
            else:
                st.error(f"Reconciliation: {status} (gap ${gap:,.0f}, tolerance ${tol:,.0f})")

        c1, c2, c3, c4 = st.columns(4)
        with c1:
            save_disabled = not final_exp.strip()
            save_btn = st.form_submit_button("💾 Save Finance Draft", disabled=save_disabled, use_container_width=True)
        with c2:
            approve_disabled = not final_exp.strip()
            approve_btn = st.form_submit_button("✅ Approve Final Explanation", disabled=approve_disabled, use_container_width=True)
        with c3:
            close_disabled = (
                not final_exp.strip() or
                (fin_exp and not fin_exp.approved_at) or
                (var and reconcile_variance(var.variance_amount, rec_amt, tim_amt, ot_amt, unexpl_amt)[0] == "Not Reconciled")
            )
            close_btn = st.form_submit_button("🔒 Close Action", disabled=close_disabled, use_container_width=True)
        with c4:
            reopen_btn = st.form_submit_button("🔄 Reopen Action", use_container_width=True)

    # Handle form submission
    if save_btn:
        save_finance_draft(
            action_id, variance_id,
            final_root, final_exp, final_class,
            rec_amt, tim_amt, ot_amt, unexpl_amt,
            final_fi, final_ma, fin_comment,
        )
        st.success("Finance draft saved.")
        st.rerun()

    if approve_btn:
        ok, msg, _ = approve_final_explanation(
            action_id, variance_id,
            final_root, final_exp, final_class,
            rec_amt, tim_amt, ot_amt, unexpl_amt,
            final_fi, final_ma, fin_comment,
            approved_by="Finance",
        )
        if ok:
            transition_action(action_id, "Finance Validation")
            st.success(msg)
            st.rerun()
        else:
            st.error(msg)

    if close_btn:
        can_close, warns = validate_close_conditions(
            action_id, var.variance_amount if var else 0,
            rec_amt, tim_amt, ot_amt, unexpl_amt,
        )
        if not can_close:
            for w in warns:
                if "required" in w.lower() or "reconciliation" in w.lower():
                    st.error(f"Cannot close: {w}")
            return
        # Save final first
        if not fin_exp or not fin_exp.approved_at:
            approve_final_explanation(
                action_id, variance_id,
                final_root, final_exp, final_class,
                rec_amt, tim_amt, ot_amt, unexpl_amt,
                final_fi, final_ma, fin_comment,
                approved_by="Finance",
            )
        transition_action(action_id, "Closed")
        st.success("Action closed successfully.")
        st.rerun()

    if reopen_btn:
        ok, msg = transition_action(action_id, "Reopened")
        if ok:
            st.success("Action reopened.")
            st.rerun()
        else:
            st.error(msg)


# ─── Tab F ────────────────────────────────────────────────────────────────────

def _render_version_history(
    action_id: str,
    all_versions: list[FinanceExplanationRecord],
    audit_logs: list,
):
    st.markdown("#### Version History")

    if all_versions:
        st.markdown("**Finance Explanation Versions**")
        for v in reversed(all_versions):
            with st.expander(f"Version {v.version_number} | {v.approved_at.strftime('%B %d, %Y') if v.approved_at else 'Draft'} | Approved by: {v.approved_by or '—'}"):
                st.markdown(f"**Root Cause:** {v.final_root_cause}")
                st.markdown(f"**Explanation:** {v.final_explanation}")
                st.markdown(f"**Classification:** {v.final_classification}")
                r1, r2, r3, r4 = st.columns(4)
                with r1: st.metric("Recurring", f"${v.recurring_amount:,.0f}")
                with r2: st.metric("Timing", f"${v.timing_amount:,.0f}")
                with r3: st.metric("One-time", f"${v.one_time_amount:,.0f}")
                with r4: st.metric("Unexplained", f"${v.unexplained_amount:,.0f}")
                st.markdown(f"**Forecast Impact:** {v.forecast_impact}")
                st.markdown(f"**Finance Comment:** {v.finance_comment}")
    else:
        st.info("No explanation versions yet.")

    if audit_logs:
        st.markdown("**Audit Trail**")
        audit_rows = []
        for log in audit_logs:
            audit_rows.append({
                "Timestamp": log.changed_at.strftime("%b %d, %Y %H:%M") if log.changed_at else "—",
                "User": log.changed_by,
                "Action": log.action,
                "Old": log.old_value[:60],
                "New": log.new_value[:60],
            })
        st.table(pd.DataFrame(audit_rows))


# ─── Main Render Function ─────────────────────────────────────────────────────

def render_management_actions_tab(
    ai_explanations: list[dict],
    period: str = "",
    total_budget: float = 0.0,
    total_actual: float = 0.0,
    openai_client=None,
):
    """
    Entry point for the Management Actions tab.
    Call this from app.py's tab5 handler.
    """
    _init_state()

    # Initialize DB
    try:
        init_db()
    except Exception as e:
        st.error(f"Failed to initialize database: {e}")
        return

    # Sync variance items from ai_explanations into DB
    for item in ai_explanations:
        var = item.get("variance", {})
        exp = item.get("explanation")
        if not var:
            continue
        var_id = var.get("variance_id") or generate_variance_id(
            period=period,
            department=var.get("Department", ""),
            project_id=var.get("Project ID"),
            cost_center=var.get("Cost Center"),
            account_code=var.get("Account"),
            account_name=var.get("Account Name"),
        )
        var_record = VarianceItemRecord(
            variance_id=var_id,
            period=period,
            department=var.get("Department", ""),
            project_id=var.get("Project ID"),
            project_name=var.get("Project Name"),
            cost_center=var.get("Cost Center"),
            account_code=var.get("Account"),
            account_name=var.get("Account Name"),
            variance_category=var.get("Category"),
            budget_amount=float(var.get("Budget", 0) or 0),
            actual_amount=float(var.get("Actual", 0) or 0),
            variance_amount=float(var.get("Variance Amount", 0) or 0),
            variance_pct=float(var.get("Variance %", 0) or 0),
            direction=var.get("Direction", "N/A"),
            materiality=var.get("Materiality", "N/A"),
            pattern=var.get("Pattern", "N/A"),
            ai_confidence=exp.confidence_score if exp else 0.0,
        )
        try:
            upsert_variance_item(var_record)
        except Exception:
            pass

        # Auto-create action if AI has one and not yet in DB
        if exp and exp.management_action:
            ma = exp.management_action
            existing_acts = get_all_actions()
            already_exists = any(
                a.variance_id == var_id and a.action_description == ma.action_description
                for a in existing_acts
            )
            if not already_exists and var_id not in st.session_state.get("ma_action_created", set()):
                act_id = generate_action_id(
                    period=period,
                    department=var.get("Department", ""),
                    project_id=var.get("Project ID"),
                    cost_center=var.get("Cost Center"),
                    account_code=var.get("Account"),
                    variance_category=var.get("Category"),
                )
                action_record = ManagementActionRecord(
                    action_id=act_id,
                    variance_id=var_id,
                    owner_name=ma.owner,
                    due_date=ma.due_date,
                    action_status=ma.status,
                    workflow_status="Draft",
                    forecast_impact=ma.forecast_impact or "",
                    action_description=ma.action_description,
                )
                try:
                    upsert_action(action_record)
                    st.session_state.ma_action_created.add(var_id)
                except Exception:
                    pass

    # ── KPI Cards ────────────────────────────────────────────────────────────
    all_actions = get_all_actions()
    _kpi_cards(all_actions)

    # ── Export Button ────────────────────────────────────────────────────────
    st.markdown("---")
    try:
        from src.excel_export import generate_excel_report
        excel_bytes = generate_excel_report(period, total_budget, total_actual)
        st.download_button(
            "📊 Export Final Variance Report (Excel)",
            data=excel_bytes,
            file_name=f"VarianceReport_{period.replace(' ','_')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    except ImportError:
        st.warning("openpyxl not installed. Run: pip install openpyxl")
    except Exception as e:
        st.warning(f"Excel export unavailable: {e}")

    st.markdown("---")

    # ── Action Queue ─────────────────────────────────────────────────────────
    selected_action_id = _action_queue(all_actions)

    # ── Action Detail Workspace ──────────────────────────────────────────────
    if selected_action_id:
        st.markdown("---")
        st.markdown(f"### Action Workspace: `{selected_action_id}`")
        # Find matching ai_explanation
        ai_match = None
        for item in ai_explanations:
            var = item.get("variance", {})
            if var.get("variance_id") == selected_action_id or \
               any(a.action_id == selected_action_id for a in get_all_actions()):
                vid = item.get("variance", {}).get("variance_id", "")
                if vid:
                    from src.database import get_action
                    act = get_action(selected_action_id)
                    if act and act.variance_id == vid:
                        ai_match = item
                        break
        _action_detail_workspace(
            action_id=selected_action_id,
            ai_explanation=ai_match,
            openai_client=openai_client,
            period=period,
            total_budget=total_budget,
            total_actual=total_actual,
        )
    else:
        st.info("👈 Select an action from the queue above to open the detail workspace.")
