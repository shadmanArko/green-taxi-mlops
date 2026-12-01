"""Measure single-prediction latency percentiles (standard library only, so it runs anywhere).

Usage: python3 tools/latency_check.py --url http://127.0.0.1:8000 --prefix "" --n 300
       [--max-p95-ms 100]
The public proxy rate-limits to 5 req/s, so measure the API itself (docker exec) or keep --n small.
Exit 1 if the p95 exceeds --max-p95-ms. Zone pairs rotate over well-observed routes.
"""

import argparse
import json
import statistics
import sys
import time
import urllib.request

ROUTES = [(74, 236), (74, 138), (74, 42), (74, 75), (75, 74), (42, 74), (74, 243), (116, 74)]


def one(url: str, prefix: str, pu: int, do: int) -> float:
    body = json.dumps({"PULocationID": pu, "DOLocationID": do}).encode()
    req = urllib.request.Request(  # noqa: S310 - operator-supplied http(s) URL
        f"{url}{prefix}/predict/route", body, {"Content-Type": "application/json"}
    )
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        resp.read()
    return (time.perf_counter() - start) * 1000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8095")
    ap.add_argument(
        "--prefix", default="/api", help="route prefix; '' when talking to the API directly"
    )
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--max-p95-ms", type=float, default=100.0)
    args = ap.parse_args()
    one(args.url, args.prefix, 74, 236)  # wake the stack if it was asleep; not part of the sample
    ms = sorted(one(args.url, args.prefix, *ROUTES[i % len(ROUTES)]) for i in range(args.n))
    q = statistics.quantiles(ms, n=100)
    result = {
        "n": args.n,
        "p50_ms": round(q[49], 1),
        "p95_ms": round(q[94], 1),
        "p99_ms": round(q[98], 1),
        "max_ms": round(ms[-1], 1),
    }
    print(json.dumps(result))
    return 0 if result["p95_ms"] <= args.max_p95_ms else 1


if __name__ == "__main__":
    sys.exit(main())
