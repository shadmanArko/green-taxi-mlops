#!/usr/bin/env bash
# Run the freshly built api + web images together and exercise the public path (web -> api).
# Usage: tools/smoke_images.sh <api-image> <web-image>
set -euo pipefail
API=${1:?api image}; WEB=${2:?web image}
NET=smoke-$$
cleanup() { docker rm -f "smoke-api-$$" "smoke-web-$$" >/dev/null 2>&1 || true; docker network rm "$NET" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker network create "$NET" >/dev/null
docker run -d --name "smoke-api-$$" --network "$NET" --network-alias api --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true "$API" >/dev/null
docker run -d --name "smoke-web-$$" --network "$NET" -p 127.0.0.1:18089:8080 --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true "$WEB" >/dev/null

for _ in $(seq 1 60); do
  curl -fsS localhost:18089/api/ready >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS localhost:18089/api/ready | grep -q ready
out=$(curl -fsS -X POST localhost:18089/api/predict/route -H 'Content-Type: application/json' \
  -d '{"PULocationID":74,"DOLocationID":236}')
echo "$out" | grep -q '"distance_source":"observed"'
echo "$out" | python3 -c 'import json,sys; m=json.load(sys.stdin)["duration_minutes"]; assert 3 < m < 40, m'
# The public side must not expose metrics or the batch endpoint.
[ "$(curl -s -o /dev/null -w '%{http_code}' localhost:18089/api/metrics)" = 404 ]
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST localhost:18089/api/predict/batch -d '{}')" = 404 ]
curl -fsS localhost:18089/ | grep -q "Green Taxi"
echo "smoke test passed: $out"
