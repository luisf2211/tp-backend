"""
Deterministic validation logic.

All DataFrames received here already use canonical internal column names,
normalised by the service layer using the client's column_mapping.

Canonical schema
----------------
billing   : employee_id, project_id, hours_billed, billed_rate
contracts : project_id (+ optionally employee_id), contract_rate, max_hours
timesheet : employee_id, employee_name, project_id, hours_worked

Join strategy (configurable via rules["contract_join_keys"]):
  - ["project_id"]                → contracts keyed by project only
  - ["employee_id", "project_id"] → contracts keyed per employee+project

Rules (all from client JSON — no hardcoded values):
  - OVERBILLING    hours_billed > max_hours * (1 + overbilling_tolerance)
  - RATE_MISMATCH  |billed_rate - contract_rate| / contract_rate > rate_tolerance_pct
  - HOURS_MISMATCH |hours_billed - hours_worked| > hours_tolerance
  - MISSING_CONTRACT   employee+project not in contracts
  - MISSING_TIMESHEET  employee+project not in timesheet
"""

from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd

from app.shared.models import IssueType, ValidationResult, ValidationStatus

# ── Required canonical columns after mapping ──────────────────────────────────
_REQUIRED_BILLING_COLS   = {"employee_id", "project_id", "hours_billed", "billed_rate"}
_REQUIRED_CONTRACT_COLS  = {"project_id", "contract_rate", "max_hours"}
_REQUIRED_TIMESHEET_COLS = {"employee_id", "project_id", "hours_worked"}


def _validate_columns(df: pd.DataFrame, required: set, label: str) -> None:
    missing = required - set(df.columns)
    if missing:
        from app.shared.exceptions import InvalidCSVError
        raise InvalidCSVError(label, f"Missing canonical columns after mapping: {missing}")


def validate_billing(
    billing_df: pd.DataFrame,
    contracts_df: pd.DataFrame,
    timesheet_df: pd.DataFrame,
    rules: Dict[str, Any],
) -> List[ValidationResult]:
    """
    Run all deterministic checks and return one ValidationResult per billing row.

    Parameters
    ----------
    billing_df   : billing data with canonical column names
    contracts_df : contract data with canonical column names
    timesheet_df : timesheet data with canonical column names
    rules        : dict loaded from client_rules/<client_id>.json
    """
    _validate_columns(billing_df,   _REQUIRED_BILLING_COLS,   "billing.csv")
    _validate_columns(contracts_df, _REQUIRED_CONTRACT_COLS,  "contracts.csv")
    _validate_columns(timesheet_df, _REQUIRED_TIMESHEET_COLS, "timesheet.csv")

    rate_tolerance: float       = rules.get("rate_tolerance_pct",    0.0)
    hours_tolerance: float      = rules.get("hours_tolerance",       0.0)
    overbilling_tolerance: float = rules.get("overbilling_tolerance", 0.0)
    contract_join_keys: list    = rules.get("contract_join_keys",    ["project_id"])

    # ── Merge billing ← timesheet (to get employee_name + hours_worked) ───────
    timesheet_join = ["employee_id", "project_id"]
    merged = billing_df.merge(
        timesheet_df,
        on=timesheet_join,
        how="left",
        suffixes=("", "_ts"),
    )

    # ── Merge billing ← contracts (on configurable join keys) ─────────────────
    merged = merged.merge(
        contracts_df,
        on=contract_join_keys,
        how="left",
        suffixes=("", "_contract"),
    )

    # ── Resolve employee display name ─────────────────────────────────────────
    # employee_name may come from timesheet; fall back to employee_id if absent
    if "employee_name" not in merged.columns:
        merged["employee_name"] = merged["employee_id"].astype(str)

    results: List[ValidationResult] = []
    for _, row in merged.iterrows():
        results.append(
            _evaluate_row(row, rate_tolerance, hours_tolerance, overbilling_tolerance)
        )

    return results


def _evaluate_row(
    row: pd.Series,
    rate_tolerance: float,
    hours_tolerance: float,
    overbilling_tolerance: float,
) -> ValidationResult:
    employee: str  = str(row.get("employee_name", row.get("employee_id", "Unknown")))
    project: str   = str(row["project_id"])
    hours_billed: float = float(row["hours_billed"])
    billed_rate: float  = float(row["billed_rate"])

    # ── Missing contract ──────────────────────────────────────────────────────
    if pd.isna(row.get("contract_rate")) or pd.isna(row.get("max_hours")):
        return ValidationResult(
            employee=employee,
            project=project,
            issue=IssueType.MISSING_CONTRACT,
            status=ValidationStatus.ERROR,
            details=f"No contract found for employee '{employee}' on project '{project}'.",
        )

    contract_rate: float = float(row["contract_rate"])
    max_hours: float     = float(row["max_hours"])

    # ── Missing timesheet ─────────────────────────────────────────────────────
    if pd.isna(row.get("hours_worked")):
        return ValidationResult(
            employee=employee,
            project=project,
            issue=IssueType.MISSING_TIMESHEET,
            status=ValidationStatus.ERROR,
            details=f"No timesheet entry found for employee '{employee}' on project '{project}'.",
        )

    hours_worked: float = float(row["hours_worked"])

    # ── Overbilling ───────────────────────────────────────────────────────────
    max_allowed = max_hours * (1 + overbilling_tolerance)
    if hours_billed > max_allowed:
        return ValidationResult(
            employee=employee,
            project=project,
            issue=IssueType.OVERBILLING,
            status=ValidationStatus.ERROR,
            details=(
                f"Billed {hours_billed}h exceeds max allowed {max_hours}h "
                f"(tolerance {overbilling_tolerance * 100:.1f}%)."
            ),
        )

    # ── Rate mismatch ─────────────────────────────────────────────────────────
    if contract_rate > 0:
        rate_diff_pct = abs(billed_rate - contract_rate) / contract_rate
    else:
        rate_diff_pct = 0.0 if billed_rate == 0 else float("inf")

    if rate_diff_pct > rate_tolerance:
        return ValidationResult(
            employee=employee,
            project=project,
            issue=IssueType.RATE_MISMATCH,
            status=ValidationStatus.ERROR,
            details=(
                f"Billed rate ${billed_rate:.2f}/h differs from contract rate "
                f"${contract_rate:.2f}/h by {rate_diff_pct * 100:.1f}% "
                f"(tolerance {rate_tolerance * 100:.1f}%)."
            ),
        )

    # ── Hours mismatch ────────────────────────────────────────────────────────
    hours_diff = abs(hours_billed - hours_worked)
    if hours_diff > hours_tolerance:
        return ValidationResult(
            employee=employee,
            project=project,
            issue=IssueType.HOURS_MISMATCH,
            status=ValidationStatus.ERROR,
            details=(
                f"Billed {hours_billed}h vs worked {hours_worked}h "
                f"(diff {hours_diff:.1f}h, tolerance {hours_tolerance}h)."
            ),
        )

    # ── All checks passed ─────────────────────────────────────────────────────
    return ValidationResult(
        employee=employee,
        project=project,
        issue=IssueType.VALID,
        status=ValidationStatus.OK,
        details="All checks passed.",
    )
