#!/usr/bin/env bash
# Validate the actual shipped Docker image, not only a development server.
set -euo pipefail

cd "$(dirname "$0")/.."
docker compose config --quiet
docker build --tag primer-workbench:ci --file Dockerfile .

container="primer-ci-${GITHUB_RUN_ID:-local}-$$"
cleanup() {
  status=$?
  if (( status != 0 )); then
    docker logs "$container" >&2 || true
  fi
  docker rm -f "$container" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

docker run --detach --rm --name "$container" \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  --publish 127.0.0.1:18082:8000 \
  --env PRIMER_OPEN_BROWSER=false \
  primer-workbench:ci >/dev/null

ready=0
for i in $(seq 1 90); do
  if curl --fail --silent http://127.0.0.1:18082/api/v1/ready >/dev/null; then
    ready=1
    break
  fi
  if [[ "$(docker inspect -f '{{.State.Running}}' "$container")" != "true" ]]; then
    echo "Docker process stopped before readiness" >&2
    exit 1
  fi
  sleep 2
done
if (( ready != 1 )); then
  echo "Docker readiness probe timed out" >&2
  exit 1
fi

python - <<'PY'
import json
from urllib.request import Request, urlopen

base = "http://127.0.0.1:18082"
# Smoke-test shipped web UI rather than only backend endpoints.
with urlopen(base + "/", timeout=10) as response:
    html = response.read(2_000_000).decode("utf-8")
    assert response.status == 200
    assert "<html" in html.lower(), "Frontend shell missing from Docker image"

for route in ("/api/v1/health", "/api/v1/ready", "/api/v1/engine"):
    with urlopen(base + route, timeout=10) as response:
        assert response.status == 200, (route, response.status)
        assert isinstance(json.load(response), dict), route

payload = json.dumps({
    "sequence": "ATGCGTACGATCGATCGTAGCGTACGTAGCTAGCGATCGTAGCTAGCTACGATCGATCGTAGCTAGCATCGATCGTAGCTAGC",
    "num_return": 1,
}).encode()
request = Request(
    base + "/api/v1/design", data=payload,
    headers={"Content-Type": "application/json"}, method="POST",
)
with urlopen(request, timeout=30) as response:
    result = json.load(response)
assert "pairs" in result and isinstance(result["pairs"], list), result
print("Docker UI, health, readiness, engine, and design smoke passed")
PY
