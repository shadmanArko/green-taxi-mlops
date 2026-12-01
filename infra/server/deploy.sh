#!/usr/bin/env bash
# Deploy (or roll back) a release on the home lab. Idempotent.
#   IMAGE_TAG=<commit sha> infra/server/deploy.sh
# Rollback = run it again with the previous SHA. Never builds: images come from GHCR.
# The serving containers are verified once and then STOPPED (scale-to-zero, ADR-0010).
set -euo pipefail

: "${IMAGE_TAG:?set IMAGE_TAG to the commit SHA of a CI-tested release}"
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
export IMAGE_TAG
export DATA_DIR=${DATA_DIR:-/srv/data/green-taxi/data}
OWNER=${OWNER:-shadmanarko}
log() { echo "$(date -u +%FT%TZ) $*"; }

serving=(docker compose -f "$HERE/compose.yaml")
gateway=(docker compose -f "$ROOT/infra/gateway/compose.yaml")

# Data dir owned by the images' non-root user (10001), created without needing root.
mkdir -p "$DATA_DIR"
docker run --rm -v "$DATA_DIR:/d" --entrypoint chown "ghcr.io/$OWNER/green-taxi-api:$IMAGE_TAG" 10001 /d 2>/dev/null \
  || docker run --rm -u 0 -v "$DATA_DIR:/d" --entrypoint chown "ghcr.io/$OWNER/green-taxi-api:$IMAGE_TAG" 10001 /d

docker network inspect green-taxi-serving >/dev/null 2>&1 || docker network create green-taxi-serving >/dev/null

log "pulling $IMAGE_TAG"
"${serving[@]}" pull --quiet
docker pull --quiet "ghcr.io/$OWNER/green-taxi-gateway:$IMAGE_TAG"
docker pull --quiet "ghcr.io/$OWNER/green-taxi-monitor:$IMAGE_TAG"

log "starting serving containers once to verify them"
"${serving[@]}" up -d --wait --no-build
# Smoke test through the same path a visitor takes: web -> proxy allow-list -> api.
"${serving[@]}" exec -T web wget -qO- --header 'Content-Type: application/json' \
  --post-data '{"PULocationID":74,"DOLocationID":236}' http://127.0.0.1:8080/api/predict/route | grep -q duration_minutes
log "smoke test passed; putting the stack to sleep (Sablier wakes it on demand)"
"${serving[@]}" stop

log "starting the gateway"
GATEWAY_IMAGE="ghcr.io/$OWNER/green-taxi-gateway:$IMAGE_TAG" "${gateway[@]}" up -d --no-build --wait

# The scheduled drift job reads the tag from here.
echo "IMAGE_TAG=$IMAGE_TAG" > "$ROOT/.deployed-tag"
log "deployed $IMAGE_TAG; local entry point http://127.0.0.1:8095"
