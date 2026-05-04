"""
Centralised configuration loaded from environment variables.
All other modules must import from here — never os.getenv directly.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    # AI provider: "groq" or "openai"
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "groq")

    # Groq (free tier)
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")

    # OpenAI (fallback / alternative)
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    # Shared AI params
    AI_MAX_TOKENS: int = int(os.getenv("AI_MAX_TOKENS", "300"))
    AI_TEMPERATURE: float = float(os.getenv("AI_TEMPERATURE", "0.3"))

    # Flask
    FLASK_ENV: str = os.getenv("FLASK_ENV", "production")
    FLASK_DEBUG: bool = os.getenv("FLASK_DEBUG", "false").lower() == "true"
    SECRET_KEY: str = os.getenv("SECRET_KEY", "change-me")

    # App
    CLIENT_RULES_DIR: str = os.getenv("CLIENT_RULES_DIR", "client_rules")
    DEFAULT_CLIENT_ID: str = os.getenv("DEFAULT_CLIENT_ID", "default")


settings = Settings()
