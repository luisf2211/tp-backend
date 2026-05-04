"""
Development entry point.

Production: use Gunicorn (see Dockerfile / docker-compose).

    python run.py
"""

import os
from app import create_app
from app.config import settings

app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", 5002))
    app.run(
        host="0.0.0.0",
        port=port,
        debug=settings.FLASK_DEBUG,
    )
