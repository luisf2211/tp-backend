"""
HTTP controller for the billing validation feature.

Exposes:
  POST /billing/validate

Accepts multipart/form-data with three CSV file fields:
  - billing
  - contracts
  - timesheet

Optional query parameter:
  - client_id (defaults to settings.DEFAULT_CLIENT_ID)
"""

from __future__ import annotations

import logging

from flask import Blueprint, jsonify, request
from flasgger import swag_from

from app.config import settings
from app.shared.exceptions import BillingValidationError, MissingFileError
from .service import run_validation

logger = logging.getLogger(__name__)

billing_bp = Blueprint("billing", __name__, url_prefix="/billing")

_SWAGGER_VALIDATE = {
    "tags": ["Billing Validation"],
    "summary": "Validate billing data against contracts and timesheets",
    "description": (
        "Accepts three CSV files via multipart/form-data, runs deterministic "
        "validation, and enriches each discrepancy with an AI-generated "
        "explanation and corrective suggestion."
    ),
    "consumes": ["multipart/form-data"],
    "parameters": [
        {
            "name": "billing",
            "in": "formData",
            "type": "file",
            "required": True,
            "description": "CSV with columns: employee_id, employee_name, project_id, hours_billed, billed_rate",
        },
        {
            "name": "contracts",
            "in": "formData",
            "type": "file",
            "required": True,
            "description": "CSV with columns: employee_id, project_id, contract_rate, max_hours",
        },
        {
            "name": "timesheet",
            "in": "formData",
            "type": "file",
            "required": True,
            "description": "CSV with columns: employee_id, project_id, hours_worked",
        },
        {
            "name": "client_id",
            "in": "query",
            "type": "string",
            "required": False,
            "description": "Client identifier used to load validation rules (default: 'default').",
        },
    ],
    "responses": {
        200: {
            "description": "Validation completed successfully.",
            "schema": {
                "type": "object",
                "properties": {
                    "client_id": {"type": "string", "example": "default"},
                    "total_records": {"type": "integer", "example": 5},
                    "total_errors": {"type": "integer", "example": 2},
                    "error_rate": {"type": "number", "example": 0.4},
                    "results": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "employee": {"type": "string"},
                                "project": {"type": "string"},
                                "issue": {"type": "string"},
                                "status": {"type": "string", "enum": ["OK", "ERROR"]},
                                "details": {"type": "string"},
                                "ai_explanation": {"type": "string"},
                                "ai_suggestion": {"type": "string"},
                            },
                        },
                    },
                },
            },
        },
        400: {"description": "Missing or invalid input files."},
        422: {"description": "CSV parsing or column validation error."},
        500: {"description": "Unexpected internal server error."},
    },
}


@billing_bp.route("/validate", methods=["POST"])
@swag_from(_SWAGGER_VALIDATE)
def validate():
    """POST /billing/validate"""
    client_id = request.args.get("client_id", settings.DEFAULT_CLIENT_ID)

    # ── File presence check ──────────────────────────────────────────────────
    required_fields = ["billing", "contracts", "timesheet"]
    for field in required_fields:
        if field not in request.files:
            raise MissingFileError(field)

    billing_bytes = request.files["billing"].read()
    contracts_bytes = request.files["contracts"].read()
    timesheet_bytes = request.files["timesheet"].read()

    # ── Delegate to service ──────────────────────────────────────────────────
    response = run_validation(
        billing_bytes=billing_bytes,
        contracts_bytes=contracts_bytes,
        timesheet_bytes=timesheet_bytes,
        client_id=client_id,
    )

    payload = response.model_dump()
    payload["error_rate"] = response.summary["error_rate"]

    return jsonify(payload), 200


# ── Global error handlers registered on the blueprint ────────────────────────

@billing_bp.errorhandler(MissingFileError)
def handle_missing_file(exc: MissingFileError):
    logger.warning("Missing file: %s", exc)
    return jsonify({"error": "missing_file", "message": str(exc)}), 400


@billing_bp.errorhandler(BillingValidationError)
def handle_validation_error(exc: BillingValidationError):
    logger.warning("Validation input error: %s", exc)
    return jsonify({"error": "validation_error", "message": str(exc)}), 422
