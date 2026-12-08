#!/usr/bin/env bash
# Forget the logged requests and the drift results derived from them.
# Use after load tests or benchmarks: they hit a handful of routes thousands of times, so the drift job
# would (correctly) report "drift" and the public Model-health page would show it to visitors.
# The drift history (drift_history.jsonl) is kept; delete it by hand to clear the "Drift over time" chart.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
# shellcheck disable=SC1091
source "$ROOT/.deployed-tag"
DATA_DIR=${DATA_DIR:-/srv/data/green-taxi/data}
OWNER=${OWNER:-shadmanarko}
docker run --rm --user 10001 -v "$DATA_DIR:/data" --entrypoint sh "ghcr.io/$OWNER/green-taxi-api:$IMAGE_TAG" \
  -c ': > /data/requests.jsonl; rm -f /data/drift_summary.json /data/drift_report.html'
echo "request log and drift results reset in $DATA_DIR"
