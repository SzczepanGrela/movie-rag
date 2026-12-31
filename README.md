# movie-rag

Describe a scene, plot or mood to search a catalog of 4,719 films. For example, try
*"children hide from raptors in a kitchen"* and check which scene matched.

[![CI/CD](https://github.com/SzczepanGrela/movie-rag/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/SzczepanGrela/movie-rag/actions)
[![MovieRAG uptime](https://incidents.betterstack.com/status-badges/v1/monitor/391ab.svg)](https://incidents.betterstack.com/?utm_source=status_badge)

[Try the public demo](https://movierag.grela.dev/). The [search evaluation](backend/eval/README.md) includes measured examples and steps to reproduce them against a running instance.

---

## Two ways to search

| | Search | Ask AI |
|---|---|---|
| Input | A mood, plot or scene | A question with clues about a film |
| Method | Vector similarity with weights for different kinds of text | A language model calls catalog tools |
| Result | Ranked films and matching excerpts | A streamed answer with movie citations |
| External requests at query time | Inference and retrieval run locally | Turnstile verification and Groq in the public demo |

The [evaluation](backend/eval/README.md) records search latency and missed
matches. Ask AI has a separate request budget and depends on provider availability.

## How it works

The two search modes share a catalog. `GET /api/movies/{movie_id}` returns film
details. `GET /health` reports database and model readiness, the release revision
and Ask AI availability. A passive `ask_ai_degraded` flag tracks three failed
answers in ten minutes without a successful answer between them. It counts
final provider errors, upstream throttling (including cooldown) and answer
timeouts once per request. A successful answer clears it. Otherwise it expires
ten minutes after the last failure. It also resets on process restart.
This signal never calls Groq, stores no query text and leaves Search readiness
unchanged. An idle service cannot establish provider availability.

The frontend proxy checks POST requests before search inference or Turnstile.
Each client has separate buckets. Search refills at two requests per second
and admits six on an idle bucket. Ask AI refills once per five seconds and
admits four on an idle bucket. HTTP 429 includes `Retry-After` in seconds.
The deployment requires a private origin behind the Cloudflare tunnel.
Only that edge should supply `CF-Connecting-IP`. If it is absent, the proxy
uses the immediate peer and clients can share a bucket. Do not expose the
containers directly. Proxy and hourly counters reset with their containers.
The shared daily admission cap and two concurrent Ask AI slots live in PostgreSQL.

Each admitted answer returns a random `X-Stream-ID`. To verify cancellation,
stop a streaming answer and match the response ID to the API's `ask_stream`
record. Look for `transport=disconnected` and `slot_released=True`. This checks
that the API observed a disconnect and released capacity. It cannot confirm
when the provider stopped computation or billing. A finished transport can
also carry a terminal error. The log excludes prompts, tokens and answers.

```
POST /api/search
  query → EmbeddingGemma (CPU) → pgvector cosine search over 118,730 vectors
        → per-kind weighting (plot · overview · scene) + best-chunk-per-movie
        → ranked films, each with the fragment that matched

POST /api/explain  (SSE, Turnstile in production)
  query → Groq GPT-OSS 120B → tool calls (search_movies, get_movie_detail,
          get_movie_scenes, get_movie_quotes) → reasoned, cited answer streamed
```

The offline import builds the catalog and index.

```
TMDB · Wikipedia → raw metadata and plot text
  ├─ Gemini 2.5 Flash → schema C: plot variants, 15–30 scene descriptions
  │                     (with mood + characters), themes, atmosphere, quotes
  ├─ EmbeddingGemma → embed plot + overview + every scene → pgvector
  │                   (768-dim, HNSW index, cosine)
  └─ posters → Cloudflare R2 (+ BlurHash placeholders)
```

The plot, the TMDB overview, and each individual scene are embedded into the index — so a film can be matched by its whole story *or* by one specific moment. The remaining structured tables (quotes, characters, themes) feed the agent's retrieval tools rather than the vector search.

## By the numbers

| | |
|---|---|
| Films | 4,719 |
| Vectors in the index | 118,730 (plot · overview · scene) |
| Embedding dimension | 768 (EmbeddingGemma) |

## Tech stack

**Backend** — Python 3.12 · FastAPI · async SQLAlchemy + asyncpg · Postgres 16 + pgvector · EmbeddingGemma (`google/embeddinggemma-300m`, runs on CPU) · Groq `openai/gpt-oss-120b` for the agentic endpoint (OpenAI-compatible client) · Pydantic · uv · ruff + mypy (strict).

**Frontend** — Vite 8 · React 19 · TypeScript · Tailwind CSS v4 · shadcn/ui · TanStack Router + Query · Bun · Biome · Server-Sent Events for streaming answers.

**Data & ML** — Gemini 2.5 Flash (offline schema-C generation) · EmbeddingGemma (embeddings) · Groq (serving-time reasoning).

**Infrastructure** — Docker · Coolify on a VPS · Cloudflare Tunnel, edge TLS, R2 object storage and Turnstile · GitHub Actions for checks and publishing immutable images to GHCR · Better Stack.

**Data sources** — TMDB supplies metadata, cast, ratings, posters and external
title IDs, including links to IMDb. Wikipedia plot sections are converted to
plain text and indexed in excerpts. The film page links to the source article and
its [CC BY-SA 4.0 license](https://creativecommons.org/licenses/by-sa/4.0/).
Gemini generates the structured plot and scene descriptions offline.

This product uses the TMDB API but is not endorsed or certified by TMDB. The
[About page](https://movierag.grela.dev/about) carries the attribution and the
[approved TMDB logo](https://www.themoviedb.org/about/logos-attribution).
Film details link to the underlying title and plot sources where available.
The [privacy page](https://movierag.grela.dev/privacy) describes browser history,
request diagnostics and the Ask AI providers.

## Architecture at a glance

```
Browser ─→ Cloudflare (edge TLS, Turnstile)
        ─→ Cloudflare Tunnel → Traefik (VPS)
        ─→ frontend container (nginx: serves the React SPA,
        │     proxies /api + /health to the api over the docker network)
        ─→ api container (FastAPI; EmbeddingGemma in-process)
              └─ Postgres + pgvector (sibling container)

Posters:      Browser ─→ Cloudflare R2 (movierag-assets.grela.dev)
Ask AI:       api ─→ Groq API ─→ SSE stream ─→ Browser
```

Run migrations with the database owner before enabling features that need a new
schema. The Coolify image promotion deploys the verified API and frontend pair.
[`docs/roadmap.md`](docs/roadmap.md) tracks public milestone scope.

For Ask AI, run `alembic upgrade head` from the exact candidate API image before
enabling `ASK_AI_PROTECTED_ENABLED`. Keep the older `ASK_AI_ENABLED` flag false
so restoring a search-only image also withdraws Ask AI. The additive migration grants `movierag_runtime`
access to the admissions table and permission to update only the slot expiry
column. Configure `GROQ_API_KEY` and `TURNSTILE_SECRET` in the API runtime and
the corresponding public `TURNSTILE_SITE_KEY` for the frontend build. Validate
the actual widget hostname and `ask_ai` action in a browser before enabling
public traffic. If Ask AI needs to be withdrawn, disable the flag or restore
the previous image pair and retain the additive table.

## Running locally

The [isolated load and failure checks](backend/eval/README.md#isolated-load-and-failure-checks)
exercise the released images with a temporary catalogue and local provider
fixtures. Run them with Docker Compose and Python 3 without setting up the ETL.

To build the app from source, install Docker with Compose v2 and request
[EmbeddingGemma access](https://huggingface.co/google/embeddinggemma-300m)
with your own Hugging Face account. In Bash, run the following from the
directory where you keep projects.

```bash
git clone https://github.com/SzczepanGrela/movie-rag.git
cd movie-rag
cp infra/.env.template infra/.env
```

Choose a local URL-safe password and replace both occurrences of `changeme` in
`infra/.env`. Compose builds the API connection string using `POSTGRES_PASSWORD`.
Host-side tools read `DATABASE_URL`. Keep `APP_ENV=dev` and leave provider keys
blank for the first run.

```bash
docker network inspect movierag_network >/dev/null 2>&1 || docker network create movierag_network
cd infra
docker compose up -d --wait db
(
  set -e
  read -rsp 'Hugging Face read token: ' HF_TOKEN
  echo
  export HF_TOKEN
  docker compose build api frontend
)
docker compose run --rm api alembic upgrade head
docker compose up -d --wait
curl -fsS http://127.0.0.1:8080/health
```

Open [the local app](http://127.0.0.1:8080/). The development override publishes
the web app, API (8000) and database (5432) on loopback. Run `docker compose down`
from `infra/` to stop them while keeping the database volume.

A fresh database has no films. Use the isolated checks above for a small test
catalog. For a separate import, install [uv](https://docs.astral.sh/uv/), run
`uv sync --frozen` in `etl/` and inspect the numbered scripts in [etl/](etl/)
with `uv run python <script> --help` before running them. Steps 01–05 include
metadata, credits, plot text, overviews and embeddings. Steps 06–08 cover
structured generation, posters and scene embeddings. Use your own API credentials,
review data permissions and check provider charges before importing. No production
dump or provider credentials are included.

Ask AI is disabled without a Groq key. The public deployment additionally
requires the protected feature flag and a Turnstile secret. Use the isolated
provider fixtures for local tests without paid API calls.

## Repository checks

Pull requests to `main` must pass the **Quality gate**. CI checks the candidate
history with Gitleaks and rejects tracked files that conflict with repository
ignore rules. It also checks the project owner's GitHub noreply identity, runs
the test suites and verifies both images together before publishing from
`main`. Production deployment requires a separate environment review.

Run these from the repository root with uv, [Bun](https://bun.sh/) and a
disposable local database configured for the tests.

```bash
bash infra/check-repository.sh
for component in backend etl; do
  (
    set -e
    cd "$component"
    uv sync --frozen
    uv run ruff check .
    uv run ruff format --check .
    uv run mypy
    uv run pytest
  ) || break
done
python3 -m unittest discover -s infra -p test_coolify_release.py
(cd frontend && bun install --frozen-lockfile && bun run check && bun run build)
```

## Status

Semantic search, movie details and Ask AI are available in the
[public demo](https://movierag.grela.dev/). Ask AI streams a cited answer after
Turnstile verification and uses a separate request budget.

## Code, model and data rights

A license for the original MovieRAG code is pending. The following materials
have their own terms.

- The API image includes EmbeddingGemma. Use and redistribution must follow
  the [Gemma Terms of Use](https://gemma.ai/resources/terms/), including
  section 3.2 and the [Prohibited Use Policy](https://gemma.ai/resources/prohibited-use/).
  Keep the [model notices](backend/notices/gemma/) with the weights.
- The frontend build generates library, style and font notices in
  `dist/notices/` and includes the [shadcn/ui license](frontend/public/notices/shadcn.txt).
  The About page links to these files.
- TMDB metadata and artwork are subject to [TMDB's terms](https://www.themoviedb.org/api-terms-of-use).
  Wikipedia excerpts retain the attribution and share-alike requirements
  described under [data sources](#tech-stack).

---

*Built by [Szczepan Grela](https://github.com/SzczepanGrela) as a portfolio and learning project — a first React app and a hands-on tour of modern RAG (atomic chunking, asymmetric embeddings, agentic tool-use, structured LLM output). Design and implementation were carried out in a guided-learning workflow with Claude (Anthropic).*
