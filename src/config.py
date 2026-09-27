"""Configuration management for KYC Copilot."""

import os
from pathlib import Path
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv

# Ensure .env is loaded if present
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
os.environ.setdefault("PHOENIX_WORKING_DIR", str(BASE_DIR / "data" / "phoenix"))


class Settings(BaseSettings):
    """Application settings loaded from environment and .env file."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment
    ENVIRONMENT: Literal["development", "testing", "production"] = "development"
    LOG_LEVEL: str = "INFO"

    # Gemini LLM
    GEMINI_API_KEY: str = Field(default="", description="Google Gemini API Key")
    GEMINI_MODEL: str = "gemini-2.5-flash"

    # Persistence
    SQLITE_DB_PATH: str = str(BASE_DIR / "data" / "kyc_copilot.db")
    CHROMA_DB_PATH: str = str(BASE_DIR / "data" / "chroma_db")

    # Observability
    PHOENIX_PROJECT_NAME: str = "kyc-copilot"
    PHOENIX_COLLECTOR_ENDPOINT: str = "http://localhost:6006"
    PHOENIX_WORKING_DIR: str = str(BASE_DIR / "data" / "phoenix")

    # Project directories
    BASE_DIR: Path = BASE_DIR
    DATA_DIR: Path = BASE_DIR / "data"
    LOGS_DIR: Path = BASE_DIR / "logs"
    TRACES_DIR: Path = BASE_DIR / "traces"
    REPORTS_DIR: Path = BASE_DIR / "reports"
    DOCS_DIR: Path = BASE_DIR / "docs"


settings = Settings()
