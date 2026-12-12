"""Shared pytest setup. Tests never touch the network or a real API key."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str):
    """Return a saved response from tests/fixtures/ (parsed JSON, or raw text for .csv)."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return json.loads(text) if name.endswith(".json") else text


@pytest.fixture
def fake_key(monkeypatch):
    """Set a fake key and clear the fallback, so tests never depend on your real environment."""
    monkeypatch.setenv("NLR_API_KEY", "test-key-123")
    monkeypatch.delenv("DATA_GOV_API_KEY", raising=False)
    return "test-key-123"
