"""Settings parsing — the deployment-time footguns."""

from __future__ import annotations

import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # Comma-separated is what a hosting dashboard or a shell-sourced .env holds.
        ("https://a.test,https://b.test", ["https://a.test", "https://b.test"]),
        ("https://a.test, https://b.test ", ["https://a.test", "https://b.test"]),
        ("https://only.test", ["https://only.test"]),
        # JSON arrays stay valid (docker-compose.yml writes this form).
        ('["https://a.test","https://b.test"]', ["https://a.test", "https://b.test"]),
        ("", []),
    ],
)
def test_cors_origins_accepts_string_and_json(
    raw: str, expected: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A list[str] setting must survive a plain env var.

    pydantic-settings json.loads() complex fields inside the env source, so
    without NoDecode a comma-separated CORS_ORIGINS raised SettingsError and took
    the whole app down at startup — which is exactly how it reached a deployment.
    """
    monkeypatch.setenv("CORS_ORIGINS", raw)
    assert Settings().CORS_ORIGINS == expected


def test_cors_origins_defaults_to_local_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert Settings().CORS_ORIGINS == ["http://localhost:3000"]
