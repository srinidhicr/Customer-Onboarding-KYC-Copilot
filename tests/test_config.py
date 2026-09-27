"""Tests for configuration loading and environment settings."""

import os
from pathlib import Path
from src.config import Settings, settings


def test_settings_defaults():
    """Verify default configuration settings."""
    assert settings.ENVIRONMENT in ["development", "testing", "production"]
    assert settings.LOG_LEVEL in ["DEBUG", "INFO", "WARNING", "ERROR"]
    assert settings.GEMINI_MODEL.startswith("gemini")
    assert isinstance(settings.BASE_DIR, Path)
    assert settings.DATA_DIR == settings.BASE_DIR / "data"
    assert settings.LOGS_DIR == settings.BASE_DIR / "logs"
    assert settings.TRACES_DIR == settings.BASE_DIR / "traces"


def test_settings_custom_env(monkeypatch):
    """Verify that environment variables override defaults."""
    monkeypatch.setenv("ENVIRONMENT", "testing")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-12345")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-custom")

    custom_settings = Settings()
    assert custom_settings.ENVIRONMENT == "testing"
    assert custom_settings.LOG_LEVEL == "DEBUG"
    assert custom_settings.GEMINI_API_KEY == "test-key-12345"
    assert custom_settings.GEMINI_MODEL == "gemini-test-custom"
