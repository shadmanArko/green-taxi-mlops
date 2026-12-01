"""Fail the pipeline if the freshly trained model is worse than the committed baseline.

Compares the best model's RMSE (as served: route distance) in reports/train_metrics.json with the
version of that file at a git ref (default: HEAD, i.e. the last commit). The training data and
code are deterministic, so an unchanged pipeline reproduces the baseline; a real regression, or a
dependency change that quietly degrades the model, is caught before an image is published.

Usage: python tools/check_regression.py [--baseline-ref origin/main] [--tolerance 0.01]
Exit 0 = ok (or no baseline yet), 1 = regression.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPORT = "reports/train_metrics.json"


def best_rmse(report: dict[str, object]) -> float:
    models = report["models"]
    if not isinstance(models, dict):
        raise TypeError("train_metrics.json: 'models' must be an object")
    return float(models[str(report["best"])]["rmse"])


def compare(new: dict[str, object], old: dict[str, object], tolerance: float) -> tuple[bool, str]:
    new_rmse, old_rmse = best_rmse(new), best_rmse(old)
    change = (new_rmse - old_rmse) / old_rmse
    msg = (
        f"best RMSE {old_rmse:.4f} ({old['best']}) -> {new_rmse:.4f} ({new['best']}): "
        f"{change:+.2%} (tolerance {tolerance:.1%})"
    )
    return change <= tolerance, msg


def baseline_at(ref: str) -> dict[str, object] | None:
    # Fixed command; `ref` is a git revision chosen by the workflow, never shell-interpreted.
    out = subprocess.run(  # noqa: S603
        ["git", "show", f"{ref}:{REPORT}"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return json.loads(out.stdout) if out.returncode == 0 else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline-ref", default="HEAD")
    ap.add_argument("--tolerance", type=float, default=0.01)
    args = ap.parse_args()
    old = baseline_at(args.baseline_ref)
    if old is None:
        print(f"no baseline at {args.baseline_ref}: nothing to compare, passing")
        return 0
    ok, msg = compare(json.loads(Path(REPORT).read_text()), old, args.tolerance)
    print(("OK: " if ok else "REGRESSION: ") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
