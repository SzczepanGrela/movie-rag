import asyncio
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import text

from app.db import AsyncSessionLocal
from app.explain.budget import admit, complete


async def test_two_workers_share_budget_and_reject_replay() -> None:
    now = datetime(2090, 1, 1, tzinfo=UTC).timestamp()
    tokens = [uuid4().hex, uuid4().hex]

    async def verify(token: str) -> str:
        async with AsyncSessionLocal() as session:
            return await admit(session, token, now, limit=1, max_concurrent=1)

    try:
        attempts = await asyncio.gather(*(verify(token) for token in tokens))
        assert sorted(attempts) == ["allowed", "spent"]
        assert await verify(tokens[attempts.index("allowed")]) == "duplicate"
    finally:
        async with AsyncSessionLocal() as session, session.begin():
            for token in tokens:
                await session.execute(
                    text("DELETE FROM ask_ai_admissions WHERE token_hash = :token"),
                    {"token": sha256(token.encode()).digest()},
                )


async def test_admissions_release_capacity_without_restoring_budget() -> None:
    now = datetime(2090, 1, 2, tzinfo=UTC).timestamp()
    tokens = [uuid4().hex for _ in range(3)]
    async with AsyncSessionLocal() as first, AsyncSessionLocal() as second:
        try:
            assert await admit(first, tokens[0], now, limit=2, max_concurrent=1) == "allowed"
            assert await admit(second, tokens[1], now, limit=2, max_concurrent=1) == "busy"
            assert await complete(first, tokens[0])
            assert not await complete(first, tokens[0])
            assert await admit(second, tokens[1], now, limit=2, max_concurrent=1) == "allowed"
            await complete(second, tokens[1])
            assert await admit(first, tokens[0], now, limit=2, max_concurrent=1) == "duplicate"
            assert await admit(first, tokens[2], now, limit=2, max_concurrent=1) == "spent"
        finally:
            async with first.begin():
                for token in tokens:
                    await first.execute(
                        text("DELETE FROM ask_ai_admissions WHERE token_hash = :token"),
                        {"token": sha256(token.encode()).digest()},
                    )
