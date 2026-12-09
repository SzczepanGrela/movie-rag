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
