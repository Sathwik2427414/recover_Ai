"""
Application configuration - all thresholds and settings.
Per SPEC.md section 6: all thresholds live here and are overridable by environment variable.
No threshold may be hard-coded elsewhere.
"""
from __future__ import annotations
from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://resolveai:resolveai@localhost:5432/resolveai"

    # Security
    JWT_SECRET: str = "change-me-in-production"
    COOKIE_DOMAIN: str = "localhost"

    # LLM
    LLM_PROVIDER: Literal["gemini", "anthropic", "openai", "groq"] = "gemini"
    LLM_API_KEY: str = ""
    LLM_MODEL_FAST: str = "gemini-2.0-flash"
    LLM_MODEL_REASONING: str = "gemini-2.5-pro"
    # Optional OpenAI-compatible base URL (e.g. Groq: https://api.groq.com/openai/v1)
    LLM_BASE_URL: str = ""

    # Embeddings
    EMBEDDING_MODEL: str = "BAAI/bge-small-en-v1.5"
    EMBEDDING_DIM: int = 384

    # Business API
    BUSINESS_API_BASE_URL: str = "http://localhost:8000/mock/v1"
    BUSINESS_API_KEY: str = "dev-business-key"

    # CORS
    FRONTEND_ORIGIN: str = "http://localhost:3000"

    # Features
    DEMO_MODE: bool = True
    LOG_LEVEL: str = "INFO"

    # --- Matching thresholds (SPEC.md section 6) ---
    MATCH_SEMANTIC_MIN: float = 0.78
    MATCH_CONFIRM_MIN: float = 0.85
    MATCH_AMBIGUITY_GAP: float = 0.07

    # --- Escalation thresholds ---
    REPEAT_ESCALATE_AT: int = 3
    CONTACT_DEBOUNCE_MINUTES: int = 10

    # --- Retrieval thresholds ---
    RETRIEVAL_TOP_K: int = 6
    RETRIEVAL_MIN_CONFIDENCE: float = 0.55

    # --- Thread loading ---
    THREAD_FULL_LOAD_MAX_TOKENS: int = 3000

    # --- SLA thresholds (hours) ---
    SLA_HOURS_PAYMENT: int = 24
    SLA_HOURS_DELIVERY: int = 72
    SLA_SWEEP_MINUTES: int = 15

    # --- Retention ---
    RETENTION_DAYS: int = 365

    # --- Session ---
    SESSION_TTL_MINUTES: int = 60

    # --- Rate limiting ---
    RATE_LIMIT_PER_MIN: int = 20

    # --- Order/refund policy thresholds ---
    REFUND_WINDOW_DAYS: int = 30
    CANCEL_WINDOW_HOURS: int = 72
    ADDRESS_CHANGE_WINDOW_HOURS: int = 72
    AUTO_REFUND_MAX_AMOUNT: float = 5000.0
    REFUND_PROCESSING_DAYS: int = 7
    TRACKING_EVENTS_LIMIT: int = 5

    # --- Risk score amount bands (INR) ---
    RISK_AMOUNT_BAND_LOW: float = 500.0
    RISK_AMOUNT_BAND_MED: float = 5000.0
    RISK_AMOUNT_BAND_HIGH: float = 20000.0

    # --- Expected response times by priority ---
    EXPECTED_RESPONSE_LOW: str = "within 2 business days"
    EXPECTED_RESPONSE_NORMAL: str = "within 1 business day"
    EXPECTED_RESPONSE_HIGH: str = "within 4 hours"
    EXPECTED_RESPONSE_URGENT: str = "within 1 hour"

    def expected_response_by_priority(self) -> dict[str, str]:
        return {
            "low": self.EXPECTED_RESPONSE_LOW,
            "normal": self.EXPECTED_RESPONSE_NORMAL,
            "high": self.EXPECTED_RESPONSE_HIGH,
            "urgent": self.EXPECTED_RESPONSE_URGENT,
        }


settings = Settings()
