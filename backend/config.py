"""Konfigurasi aplikasi backend yang dibaca dari environment / file .env."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent
BACKEND_ENV_PATH = BACKEND_DIR / ".env"
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "reports.db"


class Settings(BaseSettings):
    """Pengaturan untuk koneksi LLM dan server FastAPI."""

    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    database_path: Path = DEFAULT_DB_PATH
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_PATH,
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Mengembalikan instance Settings yang di-cache."""
    return Settings()
