"""Cross-process Ask AI budget and single-use Turnstile admissions."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

Admission = Literal["allowed", "spent", "duplicate"]


async def admit(session: AsyncSession, token: str, now: float, limit: int) -> Admission:
    day = datetime.fromtimestamp(now, tz=UTC).date()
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
        await session.execute(
            text("INSERT INTO ask_ai_admissions (token_hash, utc_day) VALUES (:token, :day)"),
            {"token": token_hash, "day": day},
        )
        await session.execute(
            text("DELETE FROM ask_ai_admissions WHERE utc_day < :retain_since"),
            {"retain_since": day - timedelta(days=1)},
        )
    return "allowed"
