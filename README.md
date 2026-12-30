# movie-rag

**Semantic movie search — find a film by its vibe, its plot, or a single scene you remember.**

Keyword search breaks the moment you don't know the exact words. MovieRAG embeds the *meaning* of 4,719 films — their plots, their atmosphere, and every individual scene — so you can search the way you actually remember movies.

[![CI/CD](https://github.com/SzczepanGrela/movie-rag/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/SzczepanGrela/movie-rag/actions)
[![MovieRAG uptime](https://incidents.betterstack.com/status-badges/v1/monitor/391ab.svg)](https://incidents.betterstack.com/?utm_source=status_badge)

[Try the public demo](https://movierag.grela.dev/). The [search evaluation](backend/eval/README.md) includes measured examples and steps to reproduce them against a running instance.

---

## Two ways to search

The app exposes two complementary modes — they share the same vector index but answer different needs.

| | **Search** · `/api/search` | **Ask AI** · `/api/explain` |
|---|---|---|
| **What it is** | pure vector similarity — instant, deterministic, no LLM | an agentic LLM that reasons over the data and cites its sources |
| **Good for** | browsing films that match a **vibe**, a **plot**, or a single remembered **scene** | naming **one** film you can't quite place — fuzzy, multi-detail, "what's that movie where…?" |
| **You get** | a ranked list with posters and relevance scores | a single reasoned answer, streamed token by token, with cited films |
| **Cost / speed** | free, instant (~0.4 s) | rate-limited, ~10–15 s (a few reasoning steps) |

A query like *"children hide from raptors in a kitchen"* or *"a lonely robot finds friendship"* is a job for **Search**. A tip-of-the-tongue question like *"what's the film where a man relives the same day over and over?"* — where the right answer might not be the closest vector — is where **Ask AI** earns its latency.

## How it works

**Serving** — two endpoints, two jobs:

```
/api/search  (instant, no LLM)
  query → EmbeddingGemma (CPU) → pgvector cosine search over 118,730 vectors
        → per-kind weighting (plot · overview · scene) + best-chunk-per-movie
        → ranked films, each with the fragment that matched

/api/explain  (agentic, SSE, Turnstile-gated)
  query → Groq GPT-OSS 120B → tool calls (search_movies, get_movie_detail,
          get_movie_scenes, get_movie_quotes) → reasoned, cited answer streamed
```

**Ingestion** — everything is precomputed offline:

```
TMDB · Wikipedia → raw metadata and plot text
  ├─ Gemini 2.5 Flash → schema C: plot variants, 15–30 scene descriptions
  │                     (with mood + characters), themes, atmosphere, quotes
  ├─ EmbeddingGemma → embed plot + overview + every scene → pgvector
  │                   (768-dim, HNSW index, cosine)
  └─ posters → Cloudflare R2 (+ BlurHash placeholders for zero layout shift)
```

The plot, the TMDB overview, and each individual scene are embedded into the index — so a film can be matched by its whole story *or* by one specific moment. The remaining structured tables (quotes, characters, themes) feed the agent's retrieval tools rather than the vector search.

## By the numbers

| | |
|---|---|
| Films | 4,719 |
| Vectors in the index | 118,730 (plot · overview · scene) |
| Embedding dimension | 768 (EmbeddingGemma) |
| Public endpoints | 2 (`/api/search`, `/api/explain`) |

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

Prerequisites: Docker + Docker Compose, [`uv`](https://docs.astral.sh/uv/) (Python), and [Bun](https://bun.sh/) (frontend).

```bash
git clone https://github.com/SzczepanGrela/movie-rag.git
cd movie-rag

# local dev secrets — set POSTGRES_PASSWORD to anything for local use
cp infra/.env.template infra/.env   # then edit

# the compose network is declared external; create it once
docker network create movierag_network

# supply HF_TOKEN in the shell using a Hugging Face account with access to EmbeddingGemma
# prepare the schema, then start the application with the dev override
cd infra
docker compose up -d --wait db
docker compose run --rm --build api alembic upgrade head
docker compose up -d --build

curl localhost:8000/health
```

Note: `/api/search` and `/api/explain` need a populated database (the offline ETL builds the vector index). `/api/explain` is skipped without a `GROQ_API_KEY`, and its Turnstile check is bypassed locally when no `TURNSTILE_SECRET` is set.

Checks (run in `backend/` and `etl/` for Python, `frontend/` for the web app):

```bash
# backend / etl
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest

# frontend
bun install
bunx biome check . && bunx tsc --noEmit && bun run build
```

## Status

Semantic search, movie details and Ask AI are available in the
[public demo](https://movierag.grela.dev/). Ask AI streams a cited answer after
Turnstile verification and uses a separate request budget.

## License

A license for the project code is pending. Catalogue data and artwork remain
subject to the terms of their respective sources.

---

*Built by [Szczepan Grela](https://github.com/SzczepanGrela) as a portfolio and learning project — a first React app and a hands-on tour of modern RAG (atomic chunking, asymmetric embeddings, agentic tool-use, structured LLM output). Design and implementation were carried out in a guided-learning workflow with Claude (Anthropic).*
