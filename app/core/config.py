from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720

    database_url: str = "postgresql+asyncpg://supportdesk:supportdesk@localhost:5432/supportdesk"
    redis_url: str = "redis://localhost:6379/0"

    # LLM
    llm_provider: Literal["anthropic", "fake"] = "anthropic"
    anthropic_api_key: str | None = None
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_max_tokens: int = 4096
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_refusal_fallback: bool = True
    judge_model: str | None = None  # defaults to llm_model

    # Retrieval
    embedding_provider: Literal["fastembed", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    reranker: Literal["cross_encoder", "lexical", "none"] = "cross_encoder"
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    retrieval_top_k: int = 6
    retrieval_candidates: int = 20
    hybrid_search: bool = True
    escalation_min_retrieval_score: float = 0.35

    # Ingestion
    ingestion_mode: Literal["queue", "sync"] = "queue"
    chunk_tokens: int = 500
    chunk_overlap_tokens: int = 80
    max_upload_mb: int = 20

    # Agent
    max_tool_iterations: int = 5
    escalation_failure_threshold: int = 2

    rate_limit_per_minute: int = 30
    auth_rate_limit_per_minute: int = 20  # per client IP, login + company registration

    # Channels (email / WhatsApp). Without credentials, replies go to the outbox only.
    public_base_url: str = "http://localhost:8000"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "support@example.com"
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_whatsapp_from: str | None = None  # e.g. "whatsapp:+14155238886"


@lru_cache
def get_settings() -> Settings:
    return Settings()
