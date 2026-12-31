"""Cross-process Ask AI budget and single-use Turnstile admissions."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

Admission = Literal["allowed", "spent", "duplicate", "busy"]
REQUEST_TIMEOUT_SECONDS = 90


async def admit(
    session: AsyncSession, token: str, now: float, limit: int, max_concurrent: int
) -> Admission:
    admitted_at = datetime.fromtimestamp(now, tz=UTC)
    day = admitted_at.date()
    token_hash = sha256(token.encode()).digest()
    async with session.begin():
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('movierag.ask_ai'))"))
        consumed = await session.scalar(
            text("SELECT EXISTS (SELECT 1 FROM ask_ai_admissions WHERE token_hash = :token)"),
            {"token": token_hash},
        )
        if consumed:
            return "duplicate"
        count = await session.scalar(
            text("SELECT count(*) FROM ask_ai_admissions WHERE utc_day = :day"),
            {"day": day},
        )
        if count is None or count >= limit:
            return "spent"
        active = await session.scalar(
            text("SELECT count(*) FROM ask_ai_admissions WHERE active_until > :now"),
            {"now": admitted_at},
        )
        if active is None or active >= max_concurrent:
            return "busy"
        await session.execute(
            text(
                "INSERT INTO ask_ai_admissions (token_hash, utc_day, active_until) "
                "VALUES (:token, :day, :active_until)"
            ),
            {
                "token": token_hash,
                "day": day,
                "active_until": admitted_at + timedelta(seconds=REQUEST_TIMEOUT_SECONDS + 5),
            },
        )
        await session.execute(
            text("DELETE FROM ask_ai_admissions WHERE utc_day < :retain_since"),
            {"retain_since": day - timedelta(days=1)},
        )
    return "allowed"


async def complete(session: AsyncSession, token: str) -> bool:
    async with session.begin():
        released = await session.scalar(
            text(
                "UPDATE ask_ai_admissions SET active_until = NULL "
                "WHERE token_hash = :token AND active_until IS NOT NULL RETURNING true"
            ),
            {"token": sha256(token.encode()).digest()},
        )
    return released is True
