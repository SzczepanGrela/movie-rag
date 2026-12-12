import asyncio
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import text

from app.db import AsyncSessionLocal
from app.explain.budget import admit


async def test_two_workers_share_budget_and_reject_replay() -> None:
    now = datetime(2090, 1, 1, tzinfo=UTC).timestamp()
    tokens = [uuid4().hex, uuid4().hex]

    async def verify(token: str) -> str:
        async with AsyncSessionLocal() as session:
            return await admit(session, token, now, limit=1)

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
