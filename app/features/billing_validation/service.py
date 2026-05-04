"""
Billing validation service — orchestrates the full validation pipeline.

Responsibilities:
1. Load client rules (validation thresholds + column mappings) from the filesystem.
2. Parse the three CSV DataFrames.
3. Normalise column names using the client-specific mapping.
4. Delegate to the deterministic validator.
5. Call the AI service for every ERROR result.
6. Return the assembled ValidationResponse.

No business logic lives here; this layer is intentionally thin.
"""

from __future__ import annotations

import json
import logging
import os
from io import BytesIO
from typing import Any, Dict

import pandas as pd

from app.config import settings
from app.shared.exceptions import (
    AIServiceError,
    ClientRulesNotFoundError,
    InvalidCSVError,
)
from app.shared.models import (
    ValidationResponse,
    ValidationResult,
    ValidationStatus,
)
from .validator import validate_billing
from .ai_service import explain_discrepancy

logger = logging.getLogger(__name__)


def _load_client_rules(client_id: str) -> Dict[str, Any]:
    """
    Load validation rules from client_rules/<client_id>.json.
    Falls back to 'default' if the specific client file is absent.
    """
    rules_dir = settings.CLIENT_RULES_DIR
    candidate = os.path.join(rules_dir, f"{client_id}.json")

    if not os.path.exists(candidate):
        logger.warning(
            "Rules file for client '%s' not found; falling back to 'default'.",
            client_id,
        )
        candidate = os.path.join(rules_dir, "default.json")

    if not os.path.exists(candidate):
        raise ClientRulesNotFoundError(client_id)

    with open(candidate, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _parse_csv(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Parse raw bytes into a DataFrame; normalise header names."""
    try:
        df = pd.read_csv(BytesIO(file_bytes))
        # Lowercase + underscores so mapping keys are predictable
        df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
        return df
    except Exception as exc:
        raise InvalidCSVError(filename, str(exc)) from exc


def _apply_column_mapping(
    df: pd.DataFrame,
    mapping: Dict[str, str],
    filename: str,
) -> pd.DataFrame:
    """
    Rename real CSV columns to canonical internal names using the client mapping.

    mapping format:  { canonical_name: actual_csv_column_after_normalisation }

    Example:
        {"billed_rate": "rate_charged", "project_id": "project"}
    → renames df["rate_charged"] → df["billed_rate"]

    Raises InvalidCSVError if a mapped source column is not found in the DataFrame.
    """
    # Invert: actual_col → canonical_col
    rename_map = {actual: canonical for canonical, actual in mapping.items()}

    missing = [col for col in rename_map if col not in df.columns]
    if missing:
        from app.shared.exceptions import InvalidCSVError
        raise InvalidCSVError(
            filename,
            f"Missing columns after normalisation: {missing}. "
            f"Available columns: {list(df.columns)}",
        )

    return df.rename(columns=rename_map)


def _enrich_with_ai(results: list[ValidationResult]) -> list[ValidationResult]:
    """
    Attach AI explanations to every ERROR result.
    Failures are logged and suppressed — the pipeline must not crash on AI errors.
    """
    enriched = []
    for result in results:
        if result.status is ValidationStatus.ERROR:
            try:
                explanation, suggestion = explain_discrepancy(result)
                enriched.append(
                    result.model_copy(
                        update={
                            "ai_explanation": explanation,
                            "ai_suggestion": suggestion,
                        }
                    )
                )
            except AIServiceError as exc:
                logger.warning(
                    "AI enrichment skipped for %s/%s: %s",
                    result.employee, result.project, exc,
                )
                enriched.append(
                    result.model_copy(
                        update={
                            "ai_explanation": "AI explanation unavailable.",
                            "ai_suggestion": None,
                        }
                    )
                )
        else:
            enriched.append(result)
    return enriched


def run_validation(
    billing_bytes: bytes,
    contracts_bytes: bytes,
    timesheet_bytes: bytes,
    client_id: str,
) -> ValidationResponse:
    """
    Full validation pipeline entry point.

    Parameters
    ----------
    billing_bytes   : raw bytes of the uploaded billing CSV
    contracts_bytes : raw bytes of the uploaded contracts CSV
    timesheet_bytes : raw bytes of the uploaded timesheet CSV
    client_id       : identifier used to load client-specific rules

    Returns
    -------
    ValidationResponse with all results, including AI explanations for errors.
    """
    rules = _load_client_rules(client_id)

    # ── Parse CSVs ───────────────────────────────────────────────────────────
    billing_df   = _parse_csv(billing_bytes,   "billing.csv")
    contracts_df = _parse_csv(contracts_bytes, "contracts.csv")
    timesheet_df = _parse_csv(timesheet_bytes, "timesheet.csv")

    # ── Normalise column names via client mapping ─────────────────────────────
    col_map = rules.get("column_mapping", {})
    if col_map:
        billing_df   = _apply_column_mapping(billing_df,   col_map.get("billing",   {}), "billing.csv")
        contracts_df = _apply_column_mapping(contracts_df, col_map.get("contracts", {}), "contracts.csv")
        timesheet_df = _apply_column_mapping(timesheet_df, col_map.get("timesheet", {}), "timesheet.csv")

    # ── Validate ──────────────────────────────────────────────────────────────
    results = validate_billing(billing_df, contracts_df, timesheet_df, rules)
    results = _enrich_with_ai(results)

    total_errors = sum(1 for r in results if r.status is ValidationStatus.ERROR)

    return ValidationResponse(
        client_id=client_id,
        total_records=len(results),
        total_errors=total_errors,
        results=results,
    )
