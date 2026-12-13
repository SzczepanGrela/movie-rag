import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from time import monotonic
from typing import Any, Protocol, cast

import openai
from anyio import move_on_after
from openai import AsyncOpenAI, AsyncStream
from openai.types.chat import ChatCompletionChunk

from app.config import settings


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ContentDelta:
    text: str


@dataclass
class ToolCallsReady:
    tool_calls: list[ToolCall]


TurnEvent = ContentDelta | ToolCallsReady


class ProviderError(Exception):
    """LLM provider failed (auth, 5xx, connection)."""


class ProviderRateLimited(ProviderError):  # noqa: N818
    """LLM provider returned a rate-limit / quota-exhausted error (HTTP 429)."""


class LLMProvider(Protocol):
    def run_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncGenerator[TurnEvent, None]:
        """Stream one assistant turn. Yields ContentDelta for text tokens and a single
        terminal ToolCallsReady if the model requested tools."""
        ...


class GroqProvider:
    def __init__(self, *, api_key: str, model: str, base_url: str) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=30, max_retries=0)
        self._model = model
        self._failures = 0
        self._cooldown_until = 0.0

    async def run_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncGenerator[TurnEvent, None]:
        if monotonic() < self._cooldown_until:
            raise ProviderRateLimited("Groq is temporarily unavailable.")
        try:
            async with aclosing(self._stream_turn(messages, tools)) as events:
                async for event in events:
                    yield event
        except ProviderRateLimited:
            self._cooldown_until = monotonic() + 30
            raise
        except ProviderError:
            self._failures += 1
            if self._failures >= 3:
                self._cooldown_until = monotonic() + 30
            raise
        else:
            self._failures = 0

    async def _stream_turn(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncGenerator[TurnEvent, None]:
        model_options = (
            {"include_reasoning": False, "reasoning_effort": "low"}
            if self._model.startswith("openai/gpt-oss-")
            else None
        )
        try:
            stream = cast(
                AsyncStream[ChatCompletionChunk],
                await self._client.chat.completions.create(
                    model=self._model,
                    messages=messages,  # type: ignore[arg-type]
                    tools=tools,  # type: ignore[arg-type]
                    parallel_tool_calls=False,
                    max_completion_tokens=2048,
                    extra_body=model_options,
                    stream=True,
                ),
            )
        except openai.RateLimitError as exc:
            raise ProviderRateLimited(str(exc)) from exc
        except openai.APIError as exc:
            raise ProviderError(str(exc)) from exc

        acc: dict[int, dict[str, str]] = {}
        try:
            async for chunk in stream:
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                if choice.finish_reason == "length":
                    raise ProviderError("Provider reached its output limit.")
                delta = choice.delta
                if delta.content:
                    yield ContentDelta(text=delta.content)
                for tcd in delta.tool_calls or []:
                    slot = acc.setdefault(tcd.index, {"id": "", "name": "", "args": ""})
                    if tcd.id:
                        slot["id"] = tcd.id
                    if tcd.function and tcd.function.name:
                        slot["name"] = tcd.function.name
                    if tcd.function and tcd.function.arguments:
                        slot["args"] += tcd.function.arguments
        except openai.RateLimitError as exc:
            raise ProviderRateLimited(str(exc)) from exc
        except openai.APIError as exc:
            raise ProviderError(str(exc)) from exc
        finally:
            with move_on_after(3, shield=True):
                await stream.close()

        if acc:
            calls = []
            for slot in acc.values():
                try:
                    arguments = json.loads(slot["args"] or "{}")
                except ValueError as exc:
                    raise ProviderError("Invalid tool arguments.") from exc
                if not isinstance(arguments, dict) or not slot["id"] or not slot["name"]:
                    raise ProviderError("Incomplete tool call.")
                calls.append(ToolCall(id=slot["id"], name=slot["name"], arguments=arguments))
            yield ToolCallsReady(tool_calls=calls)


def build_provider() -> LLMProvider | None:
    if not settings.groq_api_key:
        return None
    if settings.production and not (
        settings.ask_ai_protected_enabled and settings.turnstile_secret
    ):
        return None
    return GroqProvider(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        base_url=settings.groq_base_url,
    )
