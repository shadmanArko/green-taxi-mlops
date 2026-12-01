#!/usr/bin/env bash
# Scheduled drift job (green-taxi-drift.timer): one throwaway container, nothing resident.
# Reads the API's request log, writes the Evidently report + summary next to it.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
# shellcheck disable=SC1091
source "$ROOT/.deployed-tag"
DATA_DIR=${DATA_DIR:-/srv/data/green-taxi/data}
OWNER=${OWNER:-shadmanarko}
exec docker run --rm --user 10001 --read-only --tmpfs /tmp:size=256m \
  --cap-drop ALL --security-opt no-new-privileges:true --memory 1g --cpus 1 --pids-limit 200 \
  -v "$DATA_DIR:/data" "ghcr.io/$OWNER/green-taxi-monitor:$IMAGE_TAG"
