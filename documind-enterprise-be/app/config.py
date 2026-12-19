import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-change-me"
DEV_DEMO_PASSWORD = "ChangeMe123!"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        # Docker/Kubernetes secrets: a file per setting, named after it
        # (e.g. /run/secrets/jwt_secret). Environment variables still win.
        secrets_dir=os.environ.get("SETTINGS_SECRETS_DIR") or None,
    )

    app_name: str = "DocuMind Enterprise API"
    # Unset means production, so a forgotten variable never ships dev defaults.
    environment: Literal["development", "test", "production"] = "production"
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:3000"]

    database_driver: str = "postgresql+psycopg"
    database_host: str = "localhost"
    database_port: int = Field(default=5432, ge=1, le=65535)
    database_name: str = "documind"
    database_user: str = "documind"
    database_password: str = "documind"

    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=480, ge=5, le=7 * 24 * 60)
    seed_demo_data: bool = False
    demo_password: str = DEV_DEMO_PASSWORD

    # Optional first admin, created at startup when no admin exists yet.
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None

    # In-process rate limits (per API instance).
    login_rate_limit_per_minute: int = Field(default=10, ge=1)
    # Per client IP across all emails. Behind a reverse proxy, set uvicorn's
    # FORWARDED_ALLOW_IPS to the proxy's address so this sees real client IPs.
    login_ip_rate_limit_per_minute: int = Field(default=50, ge=1)
    chat_rate_limit_per_minute: int = Field(default=20, ge=1)
    upload_rate_limit_per_minute: int = Field(default=30, ge=1)

    # Leave endpoint blank for Amazon S3. It only exists to support explicit
    # AWS-compatible endpoints in isolated test environments.
    s3_endpoint_url: str | None = None
    s3_region: str = "ap-southeast-1"
    s3_bucket: str = "documind-enterprise-documents"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_session_token: str | None = None
    s3_use_ssl: bool = True
    # Address the browser uses for presigned download links when it differs from
    # S3_ENDPOINT_URL (e.g. Docker Compose: API reaches "s3:8333", browser "localhost:8333").
    s3_public_endpoint_url: str | None = None
    # Development convenience for local S3-compatible storage.
    s3_create_bucket_if_missing: bool = False
    s3_presigned_expiry_seconds: int = 600
    max_upload_size_mb: int = Field(default=25, ge=1, le=200)

    embedding_provider: Literal["openai"] = "openai"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    openai_api_key: str | None = None
    openai_chat_model: str = "gpt-4.1-mini"
    openai_timeout_seconds: float = Field(default=60, gt=0, le=600)
    openai_max_retries: int = Field(default=2, ge=0, le=5)
    answer_max_tokens: int = Field(default=1200, ge=64, le=16000)
    rag_top_k: int = Field(default=6, ge=1, le=20)
    chunk_size: int = Field(default=900, ge=100, le=8000)
    chunk_overlap: int = Field(default=120, ge=0, le=2000)
    # Hard caps so a single upload cannot exhaust memory or embedding budget.
    max_extracted_characters: int = Field(default=2_000_000, ge=1000)
    max_chunks_per_document: int = Field(default=2000, ge=1)
    # A DOCX is a zip: refuse ones whose XML would expand past this before parsing.
    max_docx_uncompressed_mb: int = Field(default=40, ge=1, le=1000)
    max_pdf_pages: int = Field(default=2000, ge=1)
    # A job that has not moved for this long is considered dead (restart, crash),
    # so the document can be reprocessed.
    ingestion_stale_minutes: int = Field(default=30, ge=1)

    # Retrieval quality: ignore chunks further than this cosine distance, send the
    # last few messages of the conversation, and widen the HNSW candidate list.
    rag_max_distance: float = Field(default=0.85, gt=0, le=2)
    rag_history_messages: int = Field(default=6, ge=0, le=20)
    hnsw_ef_search: int = Field(default=100, ge=10, le=1000)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def _check_production_safety(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP phải nhỏ hơn CHUNK_SIZE.")
        if not self.is_production:
            return self
        problems = []
        if self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET phải được đặt và dài ít nhất 32 ký tự")
        if self.seed_demo_data:
            problems.append("SEED_DEMO_DATA không được bật ở production")
        if self.s3_create_bucket_if_missing:
            problems.append("S3_CREATE_BUCKET_IF_MISSING chỉ dùng cho môi trường dev")
        if self.database_password == "documind":
            problems.append("DATABASE_PASSWORD đang là giá trị mặc định")
        if bool(self.bootstrap_admin_email) != bool(self.bootstrap_admin_password):
            problems.append("cần đặt cả BOOTSTRAP_ADMIN_EMAIL và BOOTSTRAP_ADMIN_PASSWORD")
        if self.bootstrap_admin_password and len(self.bootstrap_admin_password) < 12:
            problems.append("BOOTSTRAP_ADMIN_PASSWORD phải dài ít nhất 12 ký tự")
        if self.bootstrap_admin_password and len(self.bootstrap_admin_password.encode()) > 72:
            problems.append("BOOTSTRAP_ADMIN_PASSWORD không được dài quá 72 byte")
        if problems:
            raise ValueError(
                "Cấu hình production không an toàn: "
                + "; ".join(problems)
                + ". Đặt ENVIRONMENT=development khi chạy trên máy dev."
            )
        return self

    @property
    def database_url(self) -> URL:
        """Build a safely escaped SQLAlchemy URL from explicit DB settings."""
        return URL.create(
            drivername=self.database_driver,
            username=self.database_user,
            password=self.database_password,
            host=self.database_host,
            port=self.database_port,
            database=self.database_name,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
