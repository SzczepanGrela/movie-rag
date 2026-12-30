# Search evaluation

Evaluate a running MovieRAG instance with a populated catalog and vector index.
From the `backend/` directory, run the following command and supply the
instance URL. This invokes only the semantic search API.

```bash
uv run python -m eval.run_api_eval --base-url http://127.0.0.1:8000
```

The runner uses [24 labeled queries](queries.yaml) and reports the rank of the
expected film, whether it landed in the top five, the first returned title and
the backend-reported latency. Pass `--queries` to replace the sample. The local
setup in the [project README](../../README.md) describes the database and offline
ingestion required to populate the index.

## Example run, December 9, 2026

These results came from the existing private deployment, with requests sent
sequentially to its running FastAPI service. No LLM calls were made.

| Query type | First result correct | Expected film in first five | Median backend latency |
| --- | ---: | ---: | ---: |
| Plot | 8/12 | 10/12 | 640 ms |
| Scene | 6/12 | 6/12 | 552 ms |

- “children hide from velociraptors in a stainless steel kitchen” returned
  **Jurassic Park** first.
- “a hacker discovers his reality is a computer simulation” returned
  **The Matrix** second, behind **The Thirteenth Floor**.
- “two people dance in a twist contest at a retro diner” returned **Grease**
  first. The expected **Pulp Fiction** was outside the top five.

This is a small, deliberately chosen sample. The scene and plot results show
where the current ranking works and where similar films can displace the target.
The separate Ask AI feature uses retrieval tools and an LLM to write an answer
with references. The search numbers cover ranking only.

## Isolated load and failure checks

From the repository root, with Python 3 and Docker Compose v2 or newer, run

```bash
backend/eval/resilience/run.sh
```

The script uses the [December 29 release](https://github.com/SzczepanGrela/movie-rag/actions/runs/52451745570).
It checks the frontend and API revisions before sampling. The first run may
need registry access to fetch the images. For another release, change both
image digests in [compose.yaml](resilience/compose.yaml) and the expected
revision in [probe.py](resilience/probe.py) together.

Each run creates a unique Compose project with an internal network and no
published ports. The API uses the bundled EmbeddingGemma model, a fresh
PostgreSQL 16 database with pgvector, and local HTTP substitutes for Groq
and Turnstile. The script runs migrations, creates 256 synthetic films and
4,096 random 768-dimensional vectors, then removes the project's containers,
network and database volume on exit. No provider keys or catalogue dump are
required. The API is limited to two CPUs and 4 GiB, the database to one CPU
and 768 MiB.

- After one warm-up, one client searches for 10 seconds. Four clients then
  search for 90 seconds while an Ask AI stream is held open until its deadline.
  Each client waits for the response before sending the next query. A separate
  client checks readiness roughly once a second. Timings include Nginx, model
  inference, database work and the response body. Percentiles use nearest rank.
- With both Ask AI slots occupied, a third request must get HTTP 503 with
  `Retry-After` while Search still works. Disconnecting releases the upstream
  stream and database slot within five seconds. The spent admission remains
  counted and its token cannot be reused.
- The probe checks verification service failure, a single retry after a transient
  503, a provider output limit after the first token, provider throttling, the
  cooldown and per-client HTTP 429. It checks terminal events inside the SSE
  body because the initial HTTP status can be 200 even when the answer fails.
- The script stops only the disposable database, expects degraded readiness
  (HTTP 503), restarts it, and checks readiness, Search and a film detail
  without restarting the API.

A failed check stops the run. The two search phases exercise the release with
a small synthetic index. Use the labeled evaluation above for ranking quality.
Cloudflare, Traefik, real provider availability and production capacity are
outside this test.

### Local results, December 30, 2026

One complete run of release `ed7d4b4` produced the following client timings.
All 3,014 measured searches returned ten distinct films from 400 candidates.
The first row measures the warmed baseline. The second includes a slow Ask AI
stream and a simulated provider cooldown.

| Concurrent search clients | Duration | Searches | Searches/s | p50 | p95 | p99 | Max |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 10.04 s | 163 | 16.23 | 61.5 ms | 66.1 ms | 71.7 ms | 72.2 ms |
| 4 | 90.07 s | 2,851 | 31.65 | 123.3 ms | 136.1 ms | 270.8 ms | 288.9 ms |

All 100 readiness samples during the two phases passed. The probe observed
both upstream cancellation and slot release within 51 ms at a 50 ms polling
interval. The slow stream ended with `provider_timeout` after 90.01 s. The
next answer after cooldown completed. The database outage and recovery
checks also passed. Treat these figures as one local run with the resource
limits and synthetic dataset above.
