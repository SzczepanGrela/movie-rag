"""Run inside the disposable Compose network. No configurable external targets."""

import asyncio
import json
import math
import sys
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter
from urllib.parse import parse_qs

import asyncpg  # type: ignore[import-untyped]
import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import Response, StreamingResponse

REVISION = "ed7d4b47eba54e5623f038ec137fd4e3f2ba8366"
QUERIES = (
    "A train disappears in the fog",
    "A child finds a robot in the garden",
    "A pilot returns to a deserted city",
    "Two people meet for the first time on an island",
)
services = FastAPI()
calls: Counter[str] = Counter()
active: set[str] = set()


@services.post("/verify", response_model=None)
async def verify(request: Request) -> Response | dict[str, str | bool]:
    token = parse_qs((await request.body()).decode())["response"][0]
    if token == "verification-down":
        return Response(status_code=503)
    return {"success": True, "hostname": "rehearsal.test", "action": "ask_ai"}


def delta(text: str, reason: str | None = None) -> str:
    choice = {"index": 0, "delta": {"content": text}, "finish_reason": reason}
    return "data: " + json.dumps({"choices": [choice]}) + "\n\n"


@services.post("/v1/chat/completions")
async def completion(request: Request) -> Response:
    scenario = (await request.json())["messages"][1]["content"]
    calls[scenario] += 1
    if scenario == "retry" and calls[scenario] == 1:
        return Response(status_code=503)
    if scenario == "quota":
        return Response(status_code=429)

    async def stream() -> AsyncIterator[str]:
        active.add(scenario)
        try:
            yield delta("start")
            if scenario.startswith("hold"):
                # Keep the upstream connection alive past the API's 90 s deadline.
                while True:
                    await asyncio.sleep(1)
                    yield delta(".")
            yield delta("", "length" if scenario == "truncated" else "stop")
            yield "data: [DONE]\n\n"
        finally:
            active.remove(scenario)

    return StreamingResponse(stream(), media_type="text/event-stream")


async def seed(db: asyncpg.Connection) -> None:
    await db.execute("""
        SELECT setseed(0.42);
        INSERT INTO movies(id, tmdb_id, title)
        SELECT i, i, 'Fixture ' || i FROM generate_series(1, 256) i;
        INSERT INTO chunks(movie_id, chunk_index, content, token_count, embedding)
        SELECT 1 + i % 256, i / 256, 'Synthetic passage ' || i, 3,
               ARRAY(SELECT random() - 0.5 FROM generate_series(1, 768) WHERE i >= 0)::vector
        FROM generate_series(0, 4095) i;
        ANALYZE movies;
        ANALYZE chunks;
    """)


async def health(client: httpx.AsyncClient, *, offline: bool = False) -> None:
    response = await client.get("/health")
    assert response.status_code == (503 if offline else 200), response.status_code
    data = response.json()
    assert data["revision"] == REVISION and data["model"] == "ready"
    assert data["db"] == ("down" if offline else "ok")
    assert data["ask_ai_enabled"] is (not offline)


async def search(client: httpx.AsyncClient, index: int) -> None:
    response = await client.post("/api/search", json={"query": QUERIES[index % len(QUERIES)]})
    data = response.raise_for_status().json()
    assert data["total_candidates"] == 400
    assert len(data["results"]) == 10
    assert len({movie["movie_id"] for movie in data["results"]}) == 10


def report(label: str, times: list[float], duration: float) -> None:
    times.sort()
    percentiles = {
        f"p{p}": round(times[math.ceil(p * len(times) / 100) - 1], 1) for p in (50, 95, 99, 100)
    }
    print(
        label,
        len(times),
        "ok in",
        round(duration, 2),
        "s,",
        round(len(times) / duration, 2),
        "req/s, ms",
        percentiles,
    )


async def measure(client: httpx.AsyncClient, workers: int, seconds: int) -> None:
    latencies: list[float] = []
    readiness: list[float] = []
    start = perf_counter()

    async def worker(index: int) -> None:
        while (before := perf_counter()) < start + seconds:
            await search(client, index)
            latencies.append(1000 * (perf_counter() - before))
            index += 1

    async def monitor() -> None:
        while (before := perf_counter()) < start + seconds:
            await health(client)
            readiness.append(1000 * (perf_counter() - before))
            await asyncio.sleep(1)

    async with asyncio.TaskGroup() as group:
        probes = group.create_task(monitor())
        await asyncio.gather(*(worker(i) for i in range(workers)))
        elapsed = perf_counter() - start
        probes.cancel()
    report(f"search (concurrency {workers})", latencies, elapsed)
    report("health", readiness, elapsed)


def body(scenario: str, token: str | None = None) -> dict[str, str]:
    return {"query": scenario, "turnstile_token": token or scenario}


@asynccontextmanager
async def hold(client: httpx.AsyncClient, scenario: str) -> AsyncIterator[None]:
    async with client.stream("POST", "/api/explain", json=body(scenario)) as response:
        assert response.status_code == 200
        # Retain the reader until the simulated browser actually disconnects.
        lines = response.aiter_lines()
        assert await anext(lines) == "event: chunk"
        assert scenario in active
        yield


async def slots(db: asyncpg.Connection, expected: set[str]) -> None:
    deadline = perf_counter() + 5
    while True:
        count = await db.fetchval(
            "SELECT count(*) FROM ask_ai_admissions WHERE active_until IS NOT NULL"
        )
        if active == expected and count == len(expected):
            return
        assert perf_counter() < deadline, (expected, active, count)
        await asyncio.sleep(0.05)


async def ask_ai(client: httpx.AsyncClient, db: asyncpg.Connection) -> None:
    async def rejected(name: str, status: int, detail: str, token: str | None = None) -> None:
        before = calls.copy()
        response = await client.post("/api/explain", json=body(name, token))
        assert response.status_code == status, (name, response.status_code)
        assert response.json()["detail"] == detail
        if status in (429, 503):
            assert int(response.headers["retry-after"]) > 0
        assert calls == before

    async def answer(name: str, error: str | None = None) -> None:
        start = perf_counter()
        # The HTTP read timeout alone would never stop a trickling response.
        async with asyncio.timeout(105):
            response = await client.post("/api/explain", json=body(name), timeout=10)
        if error == "provider_timeout":
            elapsed = perf_counter() - start
            assert 89 <= elapsed < 105, elapsed
            print("held stream timed out after", round(elapsed, 2), "s")
        assert (
            response.status_code == 200 and "text/event-stream" in response.headers["content-type"]
        )
        events = [line for line in response.text.splitlines() if line.startswith("event: ")]
        assert events and events[-1] == ("event: error" if error else "event: done"), (name, events)
        assert events.count("event: done") + events.count("event: error") == 1
        if error:
            assert (
                json.loads(response.text.strip().splitlines()[-1].removeprefix("data: "))["code"]
                == error
            )
        else:
            assert events == ["event: chunk", "event: done"]

    await rejected("verification-down", 403, "turnstile_failed")
    async with hold(client, "hold-one"):
        async with hold(client, "hold-two"):
            await slots(db, {"hold-one", "hold-two"})
            await rejected("busy", 503, "service_busy")
            await search(client, 0)
            start = perf_counter()
        await slots(db, {"hold-one"})
        print(
            "second stream and DB slot released after", round(1000 * (perf_counter() - start)), "ms"
        )
        await answer("retry")
        assert calls["retry"] == 2
    await slots(db, set())
    await rejected("replay", 403, "turnstile_failed", token="hold-one")
    await answer("truncated", "provider_error")
    assert calls["truncated"] == 1
    print("verification outage, busy, cancellation, retry, replay and truncation passed")

    async with asyncio.TaskGroup() as group:
        group.create_task(answer("hold-timeout", "provider_timeout"))
        await slots(db, {"hold-timeout"})
        await answer("quota", "rate_limited")
        await answer("cooldown", "rate_limited")
        assert calls["quota"] == 1 and calls["cooldown"] == 0
        await measure(client, workers=4, seconds=90)
    await slots(db, set())
    await answer("recovered")
    assert calls["recovered"] == 1
    await rejected("per-client", 429, "rate_limited")
    await slots(db, set())
    assert await db.fetchval("SELECT count(*) FROM ask_ai_admissions") == 8
    print("provider timeout, cooldown, recovery, per-client limit and accounting passed")


async def main() -> None:
    async with httpx.AsyncClient(base_url="http://web:8080", timeout=10, trust_env=False) as client:
        if sys.argv[1:] == ["offline"]:
            await health(client, offline=True)
            print("database offline: readiness degraded, Ask AI disabled")
            return
        await health(client)
        assert (await client.get("/release.json")).json()["revision"] == REVISION
        if sys.argv[1:] == ["recovered"]:
            await search(client, 1)
            assert (await client.get("/api/movies/1")).raise_for_status().json()["id"] == 1
            print("database restarted: readiness, search and detail recovered")
            return

        server = uvicorn.Server(
            uvicorn.Config(services, host="0.0.0.0", port=8081, log_level="warning")
        )
        task = asyncio.create_task(server.serve())
        try:
            db = await asyncpg.connect("postgresql://postgres:local-only@db/rehearsal")
            try:
                await seed(db)
                await search(client, 0)
                await measure(client, workers=1, seconds=10)
                await ask_ai(client, db)
            finally:
                await db.close()
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    asyncio.run(main())
