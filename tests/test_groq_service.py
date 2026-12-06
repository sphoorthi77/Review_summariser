"""Tests for GroqService error handling, retries, and structured JSON parsing."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.models.schemas import GroqDraftBatchResponse
from app.services.groq_service import (
    GroqAuthError,
    GroqConfigError,
    GroqOutputError,
    GroqRateLimitError,
    GroqService,
)


def _fake_completion(text: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


def test_missing_api_key_raises_config_error(monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "")
    svc = GroqService(api_key="")
    assert svc.is_configured() is False
    with pytest.raises(GroqConfigError, match="GROQ_API_KEY is missing"):
        svc.verify_connection()


def test_auth_error_redacts_secret_and_fails_fast() -> None:
    secret = "gsk_TestSecretKey12345"

    class FakeCompletions:
        def create(self, **_kwargs):
            err = RuntimeError(f"401 Invalid API Key {secret}")
            err.status_code = 401
            raise err

    svc = GroqService(
        api_key=secret,
        client_factory=lambda _k: SimpleNamespace(
            chat=SimpleNamespace(completions=FakeCompletions())
        ),
        sleep_fn=lambda _s: None,
    )
    with pytest.raises(GroqAuthError) as exc_info:
        svc.verify_connection()
    assert secret not in str(exc_info.value)


def test_rate_limit_retries_and_raises() -> None:
    calls = {"count": 0}

    class FakeCompletions:
        def create(self, **_kwargs):
            calls["count"] += 1
            err = RuntimeError("429 rate limit exceeded")
            err.status_code = 429
            raise err

    svc = GroqService(
        api_key="gsk_dummy",
        client_factory=lambda _k: SimpleNamespace(
            chat=SimpleNamespace(completions=FakeCompletions())
        ),
        sleep_fn=lambda _s: None,
        max_retries=3,
    )
    with pytest.raises(GroqRateLimitError):
        svc.generate_structured(
            system_instruction="sys",
            prompt="user",
            response_schema=GroqDraftBatchResponse,
        )
    assert calls["count"] == 3


def test_invalid_json_retries_and_raises_output_error() -> None:
    calls = {"count": 0}

    class FakeCompletions:
        def create(self, **_kwargs):
            calls["count"] += 1
            return _fake_completion("{not valid json")

    svc = GroqService(
        api_key="gsk_dummy",
        client_factory=lambda _k: SimpleNamespace(
            chat=SimpleNamespace(completions=FakeCompletions())
        ),
        sleep_fn=lambda _s: None,
        max_retries=2,
    )
    with pytest.raises(GroqOutputError):
        svc.generate_structured(
            system_instruction="sys",
            prompt="user",
            response_schema=GroqDraftBatchResponse,
        )
    assert calls["count"] == 2


def test_parses_fenced_json_fallback() -> None:
    class FakeCompletions:
        def create(self, **_kwargs):
            return _fake_completion(
                '```json\n{"results": [{"review_id": "rev_1", "draft_response": "Thank you!"}]}\n```'
            )

    svc = GroqService(
        api_key="gsk_dummy",
        client_factory=lambda _k: SimpleNamespace(
            chat=SimpleNamespace(completions=FakeCompletions())
        ),
        sleep_fn=lambda _s: None,
    )
    parsed = svc.generate_structured(
        system_instruction="sys",
        prompt="user",
        response_schema=GroqDraftBatchResponse,
    )
    assert len(parsed.results) == 1
    assert parsed.results[0].review_id == "rev_1"
