#!/bin/sh
# Runs the search evaluation against a throwaway Postgres (same image as compose.yaml).
# Needs only Docker. Extra arguments go to run.py, e.g.: ./run.sh --options
set -eu
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
NAME="cerebro-docs-eval-$$"

cleanup() {
    docker rm -f "$NAME-pg" >/dev/null 2>&1 || true
    docker network rm "$NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

docker network create "$NAME" >/dev/null
docker run -d --name "$NAME-pg" --network "$NAME" -e POSTGRES_PASSWORD=eval pgvector/pgvector:pg17 >/dev/null
# -h forces TCP: the image's first-boot server listens on the socket only.
until docker exec "$NAME-pg" pg_isready -q -h 127.0.0.1 -U postgres; do sleep 1; done

tar c -C "$ROOT/packages" --exclude=__pycache__ --exclude='*.egg-info' cerebro-docs |
    docker run -i --rm --network "$NAME" \
        -e DATABASE_URL="postgresql://postgres:eval@$NAME-pg:5432/postgres" \
        python:3.13-slim sh -c '
            mkdir /work && cd /work && tar x &&
            pip install -q --root-user-action=ignore --disable-pip-version-check -e ./cerebro-docs httpx pyyaml &&
            python cerebro-docs/evals/run.py "$@"' sh "$@"
