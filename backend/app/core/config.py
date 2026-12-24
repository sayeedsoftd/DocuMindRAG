from functools import lru_cache
from pathlib import Path
from typing import List, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Typed application settings loaded strictly from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8-sig",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "RAG from Scratch API"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = True
    enable_docs: bool = True
    api_prefix: str = "/api"
    api_v1_prefix: str = "/api/v1"

    # Server
    host: str = "127.0.0.1"
    port: int = 8000

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database
    database_url: str = "sqlite:///./data/rag_platform.db"
    auto_create_tables: bool = True

    # Storage paths & upload constraints
    upload_dir: str = "./data/uploads"
    faiss_index_dir: str = "./data/faiss_index"
    max_upload_size_mb: int = 25
    max_files_per_upload: int = 10

    # Security & JWT
    secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    refresh_cookie_name: str = "rag_refresh_token"

    # RAG & LLM Configuration (no hardcoded keys)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chunk_size: int = 512
    chunk_overlap: int = 64
    top_k_results: int = 5
    rag_similarity_threshold: float = 0.25
    rag_max_context_chars: int = 12000
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 30.0
    gemini_max_retries: int = 3
    gemini_temperature: float = 0.2
    gemini_max_output_tokens: int = 1024

    @field_validator("chunk_overlap")
    @classmethod
    def validate_chunk_overlap(cls, value: int, info) -> int:
        chunk_size = info.data.get("chunk_size", 512)
        if value >= chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return value

    @field_validator("access_token_expire_minutes")
    @classmethod
    def validate_access_ttl(cls, value: int) -> int:
        if value < 1 or value > 1440:
            raise ValueError("access_token_expire_minutes must be between 1 and 1440")
        return value

    @field_validator("refresh_token_expire_days")
    @classmethod
    def validate_refresh_ttl(cls, value: int) -> int:
        if value < 1 or value > 90:
            raise ValueError("refresh_token_expire_days must be between 1 and 90")
        return value

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_database_url(self) -> str:
        """Resolve relative SQLite paths relative to backend/ so CWD does not break DB location."""
        if self.database_url.startswith("sqlite:///./"):
            relative = self.database_url.removeprefix("sqlite:///./")
            db_path = (BASE_DIR / relative).resolve()
            return f"sqlite:///{db_path.as_posix()}"
        return self.database_url

    @property
    def resolved_upload_dir(self) -> Path:
        path = Path(self.upload_dir)
        return path if path.is_absolute() else (BASE_DIR / path).resolve()

    @property
    def resolved_faiss_index_dir(self) -> Path:
        path = Path(self.faiss_index_dir)
        return path if path.is_absolute() else (BASE_DIR / path).resolve()

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key.strip())

    @property
    def is_auth_secret_configured(self) -> bool:
        return len(self.secret_key.strip()) >= 32

    def require_secret_key(self) -> str:
        """Return configured JWT secret key or fail closed if missing/weak."""
        key = self.secret_key.strip()
        if len(key) < 32:
            raise RuntimeError(
                "SECRET_KEY environment variable must be set to at least 32 characters."
            )
        return key


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
