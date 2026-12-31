#!/usr/bin/env bash
# Validate the shipped pair on a disposable private network.
set -euo pipefail

api_image=${1:?API image required}
web_image=${2:?Frontend image required}
revision=${3:?Revision required}
prefix="movierag-smoke-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-0}-$$"
database_image=pgvector/pgvector@sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f
database_url=postgresql+asyncpg://movierag:smoke-test-only@db:5432/movierag

cleanup() {
  docker rm -f "$prefix-web" "$prefix-api" "$prefix-db" >/dev/null 2>&1 || true
  docker network rm "$prefix" >/dev/null 2>&1 || true
}
trap cleanup EXIT

for image in "$api_image" "$web_image"; do
  test "$(docker image inspect "$image" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$revision"
done

docker network create --internal "$prefix" >/dev/null
docker run -d --name "$prefix-db" --network "$prefix" --network-alias db   -e POSTGRES_USER=movierag -e POSTGRES_PASSWORD=smoke-test-only   -e POSTGRES_DB=movierag "$database_image" >/dev/null

for attempt in {1..30}; do
  if docker exec "$prefix-db" pg_isready -h 127.0.0.1 -U movierag -d movierag >/dev/null; then
    break
  fi
  if [[ "$attempt" == 30 ]]; then
    docker logs "$prefix-db" >&2
    exit 1
  fi
  sleep 2
done

docker run --rm --network "$prefix" --cap-drop ALL   -e DATABASE_URL="$database_url" "$api_image" alembic upgrade head
docker exec "$prefix-db" psql -Xw -v ON_ERROR_STOP=1 -U movierag -d movierag   -c "INSERT INTO movies (id, tmdb_id, title) VALUES (1, 123, 'Smoke Test Film');"

docker run -d --name "$prefix-api" --network "$prefix" --network-alias api   --cap-drop ALL --init -e DATABASE_URL="$database_url" -e APP_ENV=production   -e ASK_AI_PROTECTED_ENABLED=false "$api_image" >/dev/null
docker run -d --name "$prefix-web" --network "$prefix" --network-alias frontend   --cap-drop ALL --init "$web_image" >/dev/null

for attempt in {1..60}; do
  if docker exec "$prefix-web" wget -q -O /dev/null http://127.0.0.1:8080/health; then
    break
  fi
  if [[ "$attempt" == 60 ]]; then
    docker logs "$prefix-api" >&2
    docker logs "$prefix-web" >&2
    exit 1
  fi
  sleep 2
done

docker exec -i -e EXPECTED_REVISION="$revision" "$prefix-api" python - <<'PY'
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

base = "http://frontend:8080"

def get(path):
    with urlopen(base + path, timeout=20) as response:
        return response.read()

def post(path, body):
    request = Request(
        base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)

health = json.loads(get("/health"))
assert health["status"] == "ok" and health["revision"] == os.environ["EXPECTED_REVISION"]
assert json.loads(get("/release.json"))["revision"] == os.environ["EXPECTED_REVISION"]
assert health["ask_ai_enabled"] is False
assert health["ask_ai_degraded"] is False
asset = re.search(rb'<script[^>]+src="(/assets/[^"]+\.js)"', get("/"))
assert asset is not None and get(asset[1].decode())
assert get("/privacy") == get("/")
assert get("/about") == get("/")
assert b"## react - " in get("/notices/dependencies.txt")
assert b"SIL Open Font License" in get("/notices/styles.txt")
assert b"Copyright (c) 2023 shadcn" in get("/notices/shadcn.txt")
notices = Path("/app/notices/gemma")
assert "gemma.ai/resources/terms" in (notices / "Notice").read_text()
assert "EmbeddingGemma" in (notices / "terms.txt").read_text()
assert "Gemma Prohibited Use Policy" in (notices / "prohibited-use.txt").read_text()
assert json.loads(get("/health?smoke_marker=private-test-value"))["status"] == "ok"
try:
    get("/missing-release-smoke-route")
except HTTPError as error:
    assert error.code == 404 and asset[1] in error.read()
else:
    raise AssertionError("An unknown frontend route did not return HTTP 404")
assert json.loads(get("/api/movies/1"))["title"] == "Smoke Test Film"
assert post("/api/search", {"query": "a film", "limit": 1})["results"] == []
try:
    post("/api/explain", {"query": "a film"})
except HTTPError as error:
    assert error.code == 503 and json.load(error)["detail"] == "explain_unavailable"
else:
    raise AssertionError("Ask AI became available during the search-only release")
print("Packaged assets, privacy route, HTTP 404, revision, film detail, semantic query and disabled Ask AI verified")

# Private Docker network only. Empty payloads stop at validation, before
# embedding, Turnstile or provider calls. Emulate the trusted edge here.
def attempt(path, address, forwarded="192.0.2.1"):
    headers = {"Content-Type": "application/json", "X-Forwarded-For": forwarded}
    if address:
        headers["CF-Connecting-IP"] = address
    try:
        with urlopen(Request(base + path, data=b"{}", headers=headers), timeout=5):
            raise AssertionError("Empty body unexpectedly accepted")
    except HTTPError as error:
        if error.code == 429:
            assert error.headers["Cache-Control"] == "no-store"
            assert json.load(error) == {"detail": "rate_limited"}
            return int(error.headers["Retry-After"])
        assert error.code == 422, error.code
        return 0

for path, other, delay in [
    ("/api/search", "/api/explain", 1),
    ("/api/explain", "/api/search", 5),
]:
    client = "192.0.2.35" if delay == 1 else "2001:db8::35"
    assert attempt(path, client) == 0
    for i in range(1, 10):
        wait = attempt(path, client, f"192.0.2.{i}")
        if wait:
            break
    assert wait == delay, (path, wait)
    assert attempt(other, client) == 0
    assert attempt(path, "192.0.2.36") == 0
    assert json.loads(get("/health"))["status"] == "ok"
    time.sleep(wait + 0.1)
    assert attempt(path, client) == 0
    print(path, "429, Retry-After, client and route isolation, recovery passed")
assert any(attempt("/api/explain", None) == 5 for _ in range(6))
PY

docker logs "$prefix-web" | python3 -c '
import json
import sys

records = [json.loads(line) for line in sys.stdin if line.startswith("{")]
health = [entry for entry in records if entry.get("path") == "/health"]
assert health and all(
    set(entry) == {"request_id", "method", "path", "status", "request_time"} for entry in health
), "Health access log had unexpected fields"
assert all("private-test-value" not in str(entry) for entry in records)
print("Access logs retain request diagnostics without query values")
'
