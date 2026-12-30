from httpx import ASGITransport, AsyncClient
from pytest import MonkeyPatch

from app.main import app
from app.search.embedder import FakeEmbedder


async def test_health_returns_ok_when_db_reachable(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(app.state, "embedder", FakeEmbedder(), raising=False)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "status": "ok",
        "db": "ok",
        "model": "ready",
        "revision": "development",
        "ask_ai_enabled": False,
        "ask_ai_degraded": False,
    }


async def test_health_returns_503_before_model_is_ready() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 503
    assert response.json()["model"] == "unavailable"
