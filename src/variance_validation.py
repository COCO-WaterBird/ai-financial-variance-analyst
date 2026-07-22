"""
Variance reconciliation and validation logic.
"""
from typing import Optional

from src.database import get_variance_item, get_action, get_latest_explanation_for_action


def reconcile_variance(
    variance_amount: float,
    recurring: float,
    timing: float,
    one_time: float,
    unexplained: float,
) -> tuple[str, float, float]:
    """
    Validate that driver amounts reconcile to the total variance.

    Returns (status, gap, tolerance) where status is one of:
    - Reconciled
    - Within Tolerance
    - Partially Explained
    - Not Reconciled
    """
    tolerance = max(1000.0, abs(variance_amount) * 0.01)
    explained = recurring + timing + one_time
    gap = abs(explained + unexplained - variance_amount)

    if gap <= 0.01:
        return "Reconciled", gap, tolerance
    elif gap <= tolerance:
        return "Within Tolerance", gap, tolerance
    elif gap <= abs(variance_amount) * 0.05:
        return "Partially Explained", gap, tolerance
    else:
        return "Not Reconciled", gap, tolerance


def validate_direction_consistency(
    variance_amount: float,
    direction: str,
    drivers: list,
) -> list[str]:
    """Check that variance sign matches declared direction and driver signs."""
    warnings = []
    if variance_amount == 0:
        return warnings

    is_unfavorable = variance_amount > 0
    expected = "Unfavorable" if is_unfavorable else "Favorable"
    if direction and direction != "N/A" and direction != expected:
        warnings.append(
            f"Variance amount sign ({variance_amount:,.0f}) does not match declared direction '{direction}'."
        )

    for d in drivers:
        if d.impact_amount == 0:
            continue
        d_expected = "Unfavorable" if d.impact_amount > 0 else "Favorable"
        if d.direction and d.direction != "N/A" and d.direction != d_expected:
            warnings.append(
                f"Driver '{d.driver_name}' has impact {d.impact_amount:,.0f} "
                f"but declared direction '{d.direction}'."
            )
    return warnings


def validate_action_closure(
    action_id: str,
    variance_id: str,
    variance_amount: float,
    recurring: float,
    timing: float,
    one_time: float,
    unexplained: float,
    final_explanation: str,
    owner_name: str,
    action_status: str,
) -> tuple[bool, list[str]]:
    """
    Full closure validation for an action.
    Returns (can_close, warnings).
    """
    warnings: list[str] = []
    can_close = True

    action = get_action(action_id)
    if not action:
        warnings.append("Action not found in database.")
        return False, warnings

    # Finance approval
    fin_exp = get_latest_explanation_for_action(action_id)
    if not fin_exp or not fin_exp.approved_at:
        warnings.append("Finance approval is required before closing.")
        can_close = False
    elif not final_explanation.strip():
        warnings.append("Final explanation text is blank — Finance must provide an explanation.")
        can_close = False

    # Reconciliation
    status, gap, tol = reconcile_variance(variance_amount, recurring, timing, one_time, unexplained)
    if status == "Not Reconciled":
        warnings.append(
            f"Variance is not reconciled (gap ${gap:,.0f}, tolerance ${tol:,.0f}). "
            "Resolve or document the gap before closing."
        )
        can_close = False
    elif status == "Partially Explained":
        warnings.append(
            f"Variance is only partially explained (gap ${gap:,.0f}). "
            "Consider adding an explanation for the remaining variance."
        )

    # Owner
    if not owner_name or owner_name in ("TBD", ""):
        warnings.append("Owner is not assigned — an owner is required.")
        can_close = False

    # Action status must be Completed
    if action_status and action_status != "Completed":
        warnings.append(f"Action status is '{action_status}' — must be 'Completed' to close.")

    return can_close, warnings


def get_validation_summary(
    action_id: str,
    variance_id: str,
) -> dict:
    """
    Build a full validation summary for an action workspace.
    """
    var = get_variance_item(variance_id)
    action = get_action(action_id)
    fin_exp = get_latest_explanation_for_action(action_id)

    if not var:
        return {"error": "Variance item not found."}
    if not action:
        return {"error": "Action not found."}

    recurring = fin_exp.recurring_amount if fin_exp else 0.0
    timing = fin_exp.timing_amount if fin_exp else 0.0
    one_time = fin_exp.one_time_amount if fin_exp else 0.0
    unexplained = fin_exp.unexplained_amount if fin_exp else 0.0

    recon_status, gap, tol = reconcile_variance(
        var.variance_amount, recurring, timing, one_time, unexplained
    )

    return {
        "variance_amount": var.variance_amount,
        "recurring": recurring,
        "timing": timing,
        "one_time": one_time,
        "unexplained": unexplained,
        "reconciliation_status": recon_status,
        "gap": gap,
        "tolerance": tol,
        "has_finance_approval": fin_exp.approved_at is not None if fin_exp else False,
        "has_final_explanation": bool(fin_exp and fin_exp.final_explanation.strip()) if fin_exp else False,
        "has_owner": action.owner_name not in ("TBD", "", None),
    }
