"""
Domain-specific exceptions used across the application.
"""


class BillingValidationError(Exception):
    """Raised when validation cannot proceed due to invalid input."""


class MissingFileError(BillingValidationError):
    """Raised when a required CSV file is absent from the request."""

    def __init__(self, field_name: str) -> None:
        super().__init__(f"Required file '{field_name}' is missing from the request.")
        self.field_name = field_name


class InvalidCSVError(BillingValidationError):
    """Raised when a CSV file cannot be parsed or is missing required columns."""

    def __init__(self, filename: str, detail: str) -> None:
        super().__init__(f"Invalid CSV '{filename}': {detail}")
        self.filename = filename
        self.detail = detail


class ClientRulesNotFoundError(BillingValidationError):
    """Raised when no rule file exists for the requested client_id."""

    def __init__(self, client_id: str) -> None:
        super().__init__(f"No validation rules found for client '{client_id}'.")
        self.client_id = client_id


class AIServiceError(Exception):
    """Raised when the OpenAI call fails and AI explanation cannot be produced."""
