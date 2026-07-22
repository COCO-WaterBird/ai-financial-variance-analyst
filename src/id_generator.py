"""
Stable ID generation for variance items and management actions.

IDs are deterministic based on business keys so the same variance
always gets the same ID across reruns.
"""
import hashlib
from typing import Optional


def _normalize(value: Optional[str]) -> str:
    if value is None:
        return ""
    return str(value).strip().upper()


def _safe_substr(s: str, length: int) -> str:
    return s[:length].upper().replace(" ", "-")


def _fingerprint(*parts: str) -> str:
    raw = "|".join(_normalize(p) for p in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:6]


def generate_variance_id(
    period: str,
    department: str,
    project_id: Optional[str] = None,
    cost_center: Optional[str] = None,
    account_code: Optional[str] = None,
    account_name: Optional[str] = None,
    variance_category: Optional[str] = None,
) -> str:
    """
    Generate a stable Variance ID:  VAR-<PERIOD>-<DEPT>-<SUFFIX>-<FINGERPRINT>
    e.g. VAR-2026-Q1-RD-SBC-3f2a1b
    """
    period_s = _safe_substr(_normalize(period), 10)
    dept_s = _safe_substr(_normalize(department), 8)
    proj_s = _safe_substr(_normalize(project_id or ""), 6)
    cc_s = _safe_substr(_normalize(cost_center or ""), 6)
    acct_s = _safe_substr(_normalize(account_code or account_name or ""), 6)
    cat_s = _safe_substr(_normalize(variance_category or ""), 6)
    fp = _fingerprint(period, department, project_id, cost_center, account_code, account_name)
    parts = [p for p in [period_s, dept_s, proj_s, cc_s, acct_s, cat_s] if p]
    return f"VAR-{'-'.join(parts)}-{fp}"


def generate_action_id(
    period: str,
    department: str,
    project_id: Optional[str] = None,
    cost_center: Optional[str] = None,
    account_code: Optional[str] = None,
    variance_category: Optional[str] = None,
    sequence: int = 1,
) -> str:
    """
    Generate a stable Action ID:  ACT-<PERIOD>-<DEPT>-<SUFFIX>-<SEQ>
    e.g. ACT-2026-Q1-RD-SBC-001
    """
    period_s = _safe_substr(_normalize(period), 10)
    dept_s = _safe_substr(_normalize(department), 8)
    proj_s = _safe_substr(_normalize(project_id or ""), 6)
    cc_s = _safe_substr(_normalize(cost_center or ""), 6)
    acct_s = _safe_substr(_normalize(account_code or ""), 6)
    cat_s = _safe_substr(_normalize(variance_category or ""), 6)
    parts = [p for p in [period_s, dept_s, proj_s, cc_s, acct_s, cat_s] if p]
    return f"ACT-{'-'.join(parts)}-{sequence:03d}"
