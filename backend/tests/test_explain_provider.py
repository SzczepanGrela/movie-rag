from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest

from app.config import Settings
from app.explain.provider import (
    ContentDelta,
    GroqProvider,
    ProviderError,
    ProviderRateLimited,
    ToolCallsReady,
    build_provider,
)


def test_legacy_activation_flag_cannot_enable_protected_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASK_AI_ENABLED", "true")
    settings = Settings(
        database_url="postgresql://test",
        app_env="production",
        groq_api_key="fixture",
        turnstile_secret="fixture",
    )
    monkeypatch.setattr("app.explain.provider.settings", settings)
    assert build_provider() is None
    settings.ask_ai_protected_enabled = True
    assert isinstance(build_provider(), GroqProvider)


def _chunk(content: str | None = None, tool_calls: list[Any] | None = None) -> Any:
    delta = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta, finish_reason=None)])


def _tc_fragment(index: int, id_: str | None, name: str | None, args: str | None) -> Any:
    return SimpleNamespace(
        index=index,
        id=id_,
        function=SimpleNamespace(name=name, arguments=args),
    )


class _FakeStream:
    def __init__(self, chunks: list[Any]) -> None:
        self._chunks = chunks
        self.closed = False

    async def close(self) -> None:
        self.closed = True

    def __aiter__(self) -> AsyncIterator[Any]:
        return self._gen()

    async def _gen(self) -> AsyncIterator[Any]:
        for c in self._chunks:
            yield c


async def test_run_turn_assembles_content(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = GroqProvider(api_key="x", model="m", base_url="http://local")
    stream = _FakeStream([_chunk(content="Hel"), _chunk(content="lo")])

    async def fake_create(**kwargs: Any) -> Any:
        assert kwargs["parallel_tool_calls"] is False
        assert kwargs["max_completion_tokens"] == 2048
        return stream

    monkeypatch.setattr(provider._client.chat.completions, "create", fake_create)
    events = [ev async for ev in provider.run_turn([], [])]
    assert [e.text for e in events if isinstance(e, ContentDelta)] == ["Hel", "lo"]
    assert stream.closed


async def test_run_turn_assembles_tool_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = GroqProvider(api_key="x", model="m", base_url="http://local")
    stream = _FakeStream(
        [
            _chunk(tool_calls=[_tc_fragment(0, "call_1", "search_movies", '{"semantic_')]),
            _chunk(tool_calls=[_tc_fragment(0, None, None, 'query": "plane"}')]),
        ]
    )

    async def fake_create(**kwargs: Any) -> Any:
        return stream

    monkeypatch.setattr(provider._client.chat.completions, "create", fake_create)
    events = [ev async for ev in provider.run_turn([], [])]
    ready = [e for e in events if isinstance(e, ToolCallsReady)]
    assert len(ready) == 1
    call = ready[0].tool_calls[0]
    assert call.id == "call_1"
    assert call.name == "search_movies"
    assert call.arguments == {"semantic_query": "plane"}


@pytest.mark.parametrize("arguments", ['{"incomplete":', "[]"])
async def test_invalid_tool_arguments_are_provider_errors(
    monkeypatch: pytest.MonkeyPatch, arguments: str
) -> None:
    provider = GroqProvider(api_key="x", model="m", base_url="http://local")
    tool_call = _tc_fragment(0, "call_1", "search_movies", arguments)
    stream = _FakeStream([_chunk(tool_calls=[tool_call])])

    async def fake_create(**kwargs: Any) -> Any:
        return stream

    monkeypatch.setattr(provider._client.chat.completions, "create", fake_create)
    with pytest.raises(ProviderError):
        async for _ in provider.run_turn([], []):
            pass
    assert stream.closed


async def test_run_turn_translates_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    import openai

    provider = GroqProvider(api_key="x", model="m", base_url="http://local")

    request = httpx.Request("POST", "http://local/chat/completions")
    response = httpx.Response(429, request=request)

    async def boom(**kwargs: Any) -> Any:
        raise openai.RateLimitError("429", response=response, body=None)

    monkeypatch.setattr(provider._client.chat.completions, "create", boom)
    with pytest.raises(ProviderRateLimited):
        async for _ in provider.run_turn([], []):
            pass


async def test_run_turn_translates_streaming_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx
    import openai

    provider = GroqProvider(api_key="x", model="m", base_url="http://local")

    request = httpx.Request("POST", "http://local/chat/completions")
    response = httpx.Response(429, request=request)

    class _RaisingStream:
        async def close(self) -> None:
            pass

        def __aiter__(self) -> AsyncIterator[Any]:
            return self._gen()

        async def _gen(self) -> AsyncIterator[Any]:
            raise openai.RateLimitError("429", response=response, body=None)
            yield  # pragma: no cover

    async def fake_create(**kwargs: Any) -> Any:
        return _RaisingStream()

    monkeypatch.setattr(provider._client.chat.completions, "create", fake_create)
    with pytest.raises(ProviderRateLimited):
        async for _ in provider.run_turn([], []):
            pass


async def test_groq_circuit_stops_calls_and_resumes_after_cooldown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx
    import openai

    provider = GroqProvider(api_key="x", model="m", base_url="http://local")
    now = 0.0
    calls = 0

    async def create(**kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls <= 3:
            request = httpx.Request("POST", "http://local/chat/completions")
            raise openai.APIError("temporary failure", request=request, body=None)
        return _FakeStream([_chunk(content="Recovered")])

    monkeypatch.setattr("app.explain.provider.monotonic", lambda: now)
    monkeypatch.setattr(provider._client.chat.completions, "create", create)
    for _ in range(3):
        with pytest.raises(ProviderError):
            _ = [event async for event in provider.run_turn([], [])]
    with pytest.raises(ProviderRateLimited):
        _ = [event async for event in provider.run_turn([], [])]
    assert calls == 3

    now = 31.0
    assert [event async for event in provider.run_turn([], [])] == [ContentDelta("Recovered")]
    assert calls == 4
