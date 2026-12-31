import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from uuid import uuid4

from anyio import CancelScope
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import ClientDisconnect
from starlette.types import Receive, Scope, Send

from app.db import AsyncSessionLocal
from app.explain.budget import complete


async def finish_admission(token: str) -> bool:
    # If the database is unavailable the admission frees itself on expiry.
    try:
        async with asyncio.timeout(3), AsyncSessionLocal() as session:
            return await complete(session, token)
    except (SQLAlchemyError, TimeoutError, OSError):
        return False


class AnswerResponse(StreamingResponse):
    """Close the provider and release capacity even when sending a chunk fails."""

    def __init__(self, stream: AsyncGenerator[str, None], token: str | None) -> None:
        self._stream = stream
        self._token = token
        self._stream_id = uuid4().hex
        self._finished = False
        super().__init__(
            stream,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
                "X-Stream-ID": self._stream_id,
            },
        )

    async def stream_response(self, send: Send) -> None:
        try:
            await super().stream_response(send)
            self._finished = True
        finally:
            # A disconnect can occur during send(), while the generator is suspended.
            with CancelScope(shield=True):
                await self._stream.aclose()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = time.monotonic()
        outcome = "interrupted"
        try:
            await super().__call__(scope, receive, send)
            outcome = "finished" if self._finished else "disconnected"
        except ClientDisconnect:
            outcome = "disconnected"
            raise
        finally:
            # Starlette's background task can be skipped on an ASGI send error.
            if self._token is not None:
                with CancelScope(shield=True):
                    released = await finish_admission(self._token)
                logging.getLogger("uvicorn.error").info(
                    "ask_stream id=%s transport=%s slot_released=%s elapsed_ms=%d",
                    self._stream_id,
                    outcome,
                    released,
                    (time.monotonic() - started) * 1000,
                )
