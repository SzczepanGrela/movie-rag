import asyncio
from collections.abc import AsyncGenerator
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.explain import health, router
from app.explain.health import AnswerHealth
from app.explain.provider import ContentDelta, ProviderError, ProviderRateLimited, TurnEvent
from app.explain.ratelimit import RateLimiter
from app.main import app
from app.search.embedder import FakeEmbedder


def test_window_cooldown_and_success(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 0
    monkeypatch.setattr(health, "monotonic", lambda: now)
    state = AnswerHealth()
    state.failure()
    now = 600
    state.failure()
    state.failure()
    assert not state.degraded
    now = 1199
    state.failure()
    assert state.degraded
    now = 1201
    assert state.degraded
    state.failure()
    now = 1800
    assert state.degraded
    now = 1801
    assert not state.degraded
    state.failure()
    assert not state.degraded
    state.success()
    state.failure()
    state.failure()
    assert not state.degraded


class StubProvider:
    outcome = "error"

    async def run_turn(self, messages: Any, tools: Any) -> AsyncGenerator[TurnEvent, None]:
        if self.outcome == "error":
            raise ProviderError("provider detail")
        if self.outcome == "quota":
            raise ProviderRateLimited("429")
        if self.outcome == "timeout":
            await asyncio.sleep(5)
        yield ContentDelta("answer")


async def test_failed_streams_do_not_break_search_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = StubProvider()
    monkeypatch.setattr(app.state, "answer_health", AnswerHealth())
    monkeypatch.setattr(app.state, "embedder", FakeEmbedder(), raising=False)
    monkeypatch.setattr(app.state, "provider", provider, raising=False)
    monkeypatch.setattr(app.state, "rate_limiter", RateLimiter(10, 3600, 100), raising=False)
    monkeypatch.setattr(settings, "app_env", "ci")
    monkeypatch.setattr(settings, "explain_max_retries", 2)
    monkeypatch.setattr(settings, "turnstile_secret", None)
    monkeypatch.setattr(router, "REQUEST_TIMEOUT_SECONDS", 0.1)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for outcome, marker, degraded in [
            ("error", "provider_error", False),  # three attempts, one failed answer
            ("quota", "rate_limited", False),
            ("timeout", "provider_timeout", True),
            ("success", "event: done", False),
        ]:
            provider.outcome = outcome
            stream = await client.post("/api/explain", json={"query": "private text"})
            assert stream.status_code == 200 and marker in stream.text
            result = await client.get("/health")
            assert result.status_code == 200 and result.json()["ask_ai_enabled"] is True
            assert result.json()["ask_ai_degraded"] is degraded
            assert "private text" not in result.text and "provider detail" not in result.text
