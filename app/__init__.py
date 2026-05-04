"""
Flask application factory.

Usage:
    from app import create_app
    app = create_app()
"""

from __future__ import annotations

import logging
import os

from flask import Flask, jsonify
from flask_cors import CORS
from flasgger import Swagger

from app.config import settings
from app.features.billing_validation import billing_bp
from app.shared.exceptions import BillingValidationError


def _configure_logging() -> None:
    level = logging.DEBUG if settings.FLASK_DEBUG else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )


def _configure_swagger(app: Flask) -> None:
    swagger_config = {
        "headers": [],
        "specs": [
            {
                "endpoint": "apispec",
                "route": "/apispec.json",
                "rule_filter": lambda rule: True,
                "model_filter": lambda tag: True,
            }
        ],
        "static_url_path": "/flasgger_static",
        "swagger_ui": True,
        "specs_route": "/docs/",
    }

    template = {
        "info": {
            "title": "Billing Validation API",
            "description": (
                "AI-powered billing validation platform. "
                "Validates billing data against contracts and timesheets, "
                "detects discrepancies, and uses GPT-4o-mini to explain issues."
            ),
            "version": "1.0.0",
            "contact": {"name": "Engineering Team"},
        },
        "basePath": "/",
        "schemes": ["http", "https"],
    }

    Swagger(app, config=swagger_config, template=template)


def create_app() -> Flask:
    """Application factory — instantiate, configure, and return the Flask app."""
    _configure_logging()

    app = Flask(__name__)
    app.secret_key = settings.SECRET_KEY

    # ── CORS ──────────────────────────────────────────────────────────────────
    CORS(app, resources={r"/*": {"origins": "*"}})

    # ── Blueprints ────────────────────────────────────────────────────────────
    app.register_blueprint(billing_bp)

    # ── Swagger ───────────────────────────────────────────────────────────────
    _configure_swagger(app)

    # ── Global error handlers ─────────────────────────────────────────────────
    @app.errorhandler(BillingValidationError)
    def handle_domain_error(exc: BillingValidationError):
        return jsonify({"error": "domain_error", "message": str(exc)}), 422

    @app.errorhandler(404)
    def handle_not_found(_):
        return jsonify({"error": "not_found", "message": "The requested endpoint does not exist."}), 404

    @app.errorhandler(405)
    def handle_method_not_allowed(_):
        return jsonify({"error": "method_not_allowed", "message": "HTTP method not allowed on this endpoint."}), 405

    @app.errorhandler(500)
    def handle_internal_error(exc: Exception):
        logging.getLogger(__name__).exception("Unhandled exception")
        return jsonify({"error": "internal_error", "message": "An unexpected error occurred."}), 500

    # ── Health check ──────────────────────────────────────────────────────────
    @app.route("/health", methods=["GET"])
    def health():
        return jsonify({"status": "ok", "version": "1.0.0"}), 200

    return app
