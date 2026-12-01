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
ready=$(curl -fsS localhost:18089/api/ready)
grep -q ready <<<"$ready"
out=$(curl -fsS -X POST localhost:18089/api/predict/route -H 'Content-Type: application/json' \
  -d '{"PULocationID":74,"DOLocationID":236}')
grep -q '"distance_source":"observed"' <<<"$out"
python3 -c 'import json,sys; r=json.loads(sys.argv[1]); assert 3 < r["duration_minutes"] < 40 and r["time_source"] == "now" and 0 <= r["hour"] <= 23' "$out"
# The public side must not expose metrics or the batch endpoint.
[ "$(curl -s -o /dev/null -w '%{http_code}' localhost:18089/api/metrics)" = 404 ]
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST localhost:18089/api/predict/batch -d '{}')" = 404 ]
# Capture first: `curl | grep -q` makes curl fail with exit 23 (broken pipe) once the page outgrows the pipe buffer.
page=$(curl -fsS localhost:18089/)
grep -q "Green Taxi" <<<"$page"
grep -q "og:image" <<<"$page"
eng=$(curl -fsS localhost:18089/engineering.html)
grep -q "How it was built" <<<"$eng"
# Rate limits are per visitor: one client exhausting its bucket must not affect another.
# (nginx trusts X-Client-IP because only the gateway can reach it; here we play the gateway.)
call() { curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:18089/api/predict/route \
  -H 'Content-Type: application/json' -H "X-Client-IP: $1" -d '{"PULocationID":74,"DOLocationID":236}'; }
burst=$(for _ in $(seq 1 40); do call 203.0.113.10 & done; wait)
limited=$(grep -c 429 <<<"$burst" || true)
[ "$limited" -ge 10 ]                      # the noisy visitor is limited ...
[ "$(call 203.0.113.11)" = 200 ]           # ... a different visitor is not
[ "$(call 2001:db8::7)" = 200 ]            # IPv6 visitors work too
echo "smoke test passed: $out (noisy visitor limited on $limited/40 calls, others unaffected)"
