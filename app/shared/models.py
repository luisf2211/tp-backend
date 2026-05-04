"""
Pure data models (no business logic).
Pydantic is used so every model is serialisable to dict/JSON out of the box.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class ValidationStatus(str, Enum):
    OK = "OK"
    ERROR = "ERROR"


class IssueType(str, Enum):
    OVERBILLING = "OVERBILLING"
    RATE_MISMATCH = "RATE_MISMATCH"
    HOURS_MISMATCH = "HOURS_MISMATCH"
    MISSING_CONTRACT = "MISSING_CONTRACT"
    MISSING_TIMESHEET = "MISSING_TIMESHEET"
    VALID = "VALID"


class ValidationResult(BaseModel):
    employee: str
    project: str
    issue: IssueType
    status: ValidationStatus
    details: Optional[str] = Field(
        default=None,
        description="Human-readable description of the discrepancy values.",
    )
    ai_explanation: Optional[str] = Field(
        default=None,
        description="AI-generated explanation of the issue (only for ERROR status).",
    )
    ai_suggestion: Optional[str] = Field(
        default=None,
        description="AI-generated corrective action (only for ERROR status).",
    )


class ValidationResponse(BaseModel):
    client_id: str
    total_records: int
    total_errors: int
    results: List[ValidationResult]

    @property
    def summary(self) -> dict:
        return {
            "client_id": self.client_id,
            "total_records": self.total_records,
            "total_errors": self.total_errors,
            "error_rate": (
                round(self.total_errors / self.total_records, 4)
                if self.total_records
                else 0.0
            ),
        }
