import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator, MutableMapping
from hashlib import sha256
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from starlette.requests import ClientDisconnect

from app.config import settings
from app.db import AsyncSessionLocal, get_session
from app.explain.health import AnswerHealth
from app.explain.provider import ContentDelta, TurnEvent
from app.explain.ratelimit import RateLimiter
from app.explain.router import get_provider, get_rate_limiter, get_turnstile_verifier
from app.main import app
from app.search.embedder import FakeEmbedder, get_embedder


class _ScriptedProvider:
    def __init__(self, script: list[list[TurnEvent]]) -> None:
        self._script = script
        self._i = 0

    async def run_turn(self, messages: Any, tools: Any) -> AsyncGenerator[TurnEvent, None]:
        turn = self._script[self._i]
        self._i += 1
        for ev in turn:
            yield ev


async def _fake_session() -> AsyncIterator[Any]:
    yield object()


async def test_explain_endpoint_streams_sse() -> None:
    script: list[list[TurnEvent]] = [[ContentDelta("Hi "), ContentDelta("there.")]]
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: _ScriptedProvider(script)
    app.dependency_overrides[get_turnstile_verifier] = _ok_verifier
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/explain", json={"query": "something happy"})
            assert resp.status_code == 200
            assert resp.headers["content-type"].startswith("text/event-stream")
            assert "event: chunk" in resp.text
            assert "event: done" in resp.text
    finally:
        app.dependency_overrides.clear()


async def test_explain_endpoint_503_without_provider() -> None:
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: None
    app.dependency_overrides[get_turnstile_verifier] = _ok_verifier
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/explain", json={"query": "x"})
            assert resp.status_code == 503
    finally:
        app.dependency_overrides.clear()


async def test_explain_endpoint_422_on_empty_query() -> None:
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: object()
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/explain", json={"query": ""})
            assert resp.status_code == 422
    finally:
        app.dependency_overrides.clear()


def _ok_verifier() -> Any:
    async def _v(token: str | None, ip: str) -> bool:
        return True

    return _v


def _fail_verifier() -> Any:
    async def _v(token: str | None, ip: str) -> bool:
        return False

    return _v


async def test_explain_403_when_turnstile_fails() -> None:
    script: list[list[TurnEvent]] = [[ContentDelta("hi")]]
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: _ScriptedProvider(script)
    app.dependency_overrides[get_turnstile_verifier] = _fail_verifier
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/explain", json={"query": "x"})
            assert resp.status_code == 403
            assert resp.json()["detail"] == "turnstile_failed"
    finally:
        app.dependency_overrides.clear()


async def test_explain_429_when_per_ip_limit_exceeded() -> None:
    script: list[list[TurnEvent]] = [[ContentDelta("hi")]]
    rl = RateLimiter(per_ip_limit=1, window_seconds=3600, global_daily_cap=100)
    rl.check("192.0.2.1", now=time.time())
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: _ScriptedProvider(script)
    app.dependency_overrides[get_turnstile_verifier] = _ok_verifier
    app.dependency_overrides[get_rate_limiter] = lambda: rl
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/explain",
                json={"query": "x"},
                headers={"cf-connecting-ip": "192.0.2.1", "x-forwarded-for": "192.0.2.2"},
            )
            assert resp.status_code == 429
            assert resp.json()["detail"] == "rate_limited"
            assert resp.headers.get("retry-after") is not None
            other = await client.post(
                "/api/explain", json={"query": "x"}, headers={"cf-connecting-ip": "192.0.2.2"}
            )
            assert other.status_code == 200 and "event: done" in other.text
    finally:
        app.dependency_overrides.clear()


async def test_explain_503_when_global_cap_exceeded() -> None:
    script: list[list[TurnEvent]] = [[ContentDelta("hi")]]
    rl = RateLimiter(per_ip_limit=100, window_seconds=3600, global_daily_cap=1)
    rl.check("other", now=time.time())
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: _ScriptedProvider(script)
    app.dependency_overrides[get_turnstile_verifier] = _ok_verifier
    app.dependency_overrides[get_rate_limiter] = lambda: rl
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/explain",
                json={"query": "x"},
                headers={"x-forwarded-for": "1.2.3.4"},
            )
            assert resp.status_code == 503
            assert resp.json()["detail"] == "service_busy"
    finally:
        app.dependency_overrides.clear()


async def test_explain_200_happy_path_with_protection() -> None:
    script: list[list[TurnEvent]] = [[ContentDelta("Hi "), ContentDelta("there.")]]
    rl = RateLimiter(per_ip_limit=10, window_seconds=3600, global_daily_cap=100)
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_session] = _fake_session
    app.dependency_overrides[get_provider] = lambda: _ScriptedProvider(script)
    app.dependency_overrides[get_turnstile_verifier] = _ok_verifier
    app.dependency_overrides[get_rate_limiter] = lambda: rl
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/explain", json={"query": "happy"})
            assert resp.status_code == 200
            assert "event: done" in resp.text
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("spec", ["2.3", "2.4"])
async def test_disconnect_closes_provider_and_releases_admission(
    monkeypatch: pytest.MonkeyPatch,
    spec: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    token = uuid4().hex
    token_hash = sha256(token.encode()).digest()
    health = AnswerHealth()
    health.failure()
    health.failure()
    monkeypatch.setattr(app.state, "answer_health", health)
    disconnected = asyncio.Event()
    provider_closed = asyncio.Event()
    payload = json.dumps({"query": "test disconnect", "turnstile_token": token}).encode()
    sent_request = False
    status = 0
    stream_id = ""

    class Provider:
        async def run_turn(self, messages: Any, tools: Any) -> AsyncGenerator[TurnEvent, None]:
            try:
                yield ContentDelta("first chunk")
                await asyncio.Event().wait()
            finally:
                provider_closed.set()

    async def receive() -> dict[str, Any]:
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        nonlocal status, stream_id
        if message["type"] == "http.response.start":
            status = message["status"]
            stream_id = dict(message["headers"])[b"x-stream-id"].decode()
        elif b"first chunk" in message["body"]:
            if spec == "2.4":
                raise OSError("send failed")
            disconnected.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec},
        "method": "POST",
        "scheme": "http",
        "path": "/api/explain",
        "query_string": b"",
        "headers": [(b"content-type", b"application/json"), (b"x-stream-id", b"caller-id")],
    }
    monkeypatch.setattr(settings, "app_env", "production")
    app.dependency_overrides[get_embedder] = FakeEmbedder
    app.dependency_overrides[get_provider] = Provider
    app.dependency_overrides[get_turnstile_verifier] = _ok_verifier
    try:
        if spec == "2.4":
            with pytest.raises(ClientDisconnect):
                await asyncio.wait_for(app(scope, receive, send), timeout=5)
        else:
            await asyncio.wait_for(app(scope, receive, send), timeout=5)
        assert status == 200 and provider_closed.is_set()
        assert len(stream_id) == 32 and stream_id.isalnum()
        assert f"id={stream_id} transport=disconnected slot_released=True" in caplog.text
        assert all(v not in caplog.text for v in [token, "test disconnect", "first chunk"])
        assert not health.degraded
        health.failure()
        assert health.degraded  # disconnect neither counts nor clears earlier failures
        async with AsyncSessionLocal() as session:
            assert (
                await session.scalar(
                    text(
                        "SELECT active_until IS NULL FROM ask_ai_admissions WHERE token_hash = :key"
                    ),
                    {"key": token_hash},
                )
                is True
            )
    finally:
        app.dependency_overrides.clear()
        async with AsyncSessionLocal.begin() as session:
            await session.execute(
                text("DELETE FROM ask_ai_admissions WHERE token_hash = :key"), {"key": token_hash}
            )
