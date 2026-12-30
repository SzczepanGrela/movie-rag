#!/bin/sh
set -eu
cd "$(dirname "$0")"

# Always use a new Compose project, even in a checkout with a local .env.
project="movierag-rehearsal-$(python3 -c 'import uuid; print(uuid.uuid4().hex)')"
stack() {
    docker compose --env-file /dev/null -p "$project" -f compose.yaml "$@"
}
trap 'stack down --volumes --timeout 5' EXIT
trap 'exit 1' INT TERM
stack up -d --wait --wait-timeout 60 db
stack run --rm --no-deps api alembic upgrade head
stack up -d --wait --wait-timeout 150 web
stack run --rm --no-deps --use-aliases probe
stack stop db
stack run --rm --no-deps probe python /probe.py offline
stack up -d --wait --wait-timeout 60 db
stack run --rm --no-deps probe python /probe.py recovered
