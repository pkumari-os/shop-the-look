import os

import pytest

from app.core.config import Settings


def test_default_settings_load():
    s = Settings(_env_file=None)
    assert s.vision_provider == "mock"
    assert s.vlm_timeout_s == 60
    assert s.storage_dir == "./data/generated"
    assert s.app_version == "1.0.0"


def test_env_override(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VLM_TIMEOUT_S", "120")
    monkeypatch.setenv("VISION_PROVIDER", "qwen_vl")
    s = Settings(_env_file=None)
    assert s.vlm_timeout_s == 120
    assert s.vision_provider == "qwen_vl"


def test_invalid_numeric_setting_fails_fast(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "abc")
    with pytest.raises(Exception):
        Settings(_env_file=None)


def test_negative_timeout_rejected(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VLM_TIMEOUT_S", "0")
    with pytest.raises(Exception):
        Settings(_env_file=None)


def test_missing_api_key_boots_fine():
    """Server boots even with missing API keys — only the affected endpoint returns 503."""
    s = Settings(_env_file=None)
    assert s.ebay_client_id == ""
    assert s.etsy_api_key == ""
