"""Slice metrics for the model card: error by distance band, borough, daypart and route evidence.

Scores the packaged model on the held-out (latest 20%) trips with the API's route distances.
Writes reports/model_card_stats.json. Usage: uv run python tools/model_card_stats.py
"""

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from greentaxi import config, preprocess, routes
from greentaxi.ingest import load_raw
from greentaxi.metrics import evaluate

ROOT = Path(__file__).resolve().parents[1]


def band(miles: float) -> str:
    return "short (<1 mi)" if miles < 1 else "medium (1-3 mi)" if miles < 3 else "long (>=3 mi)"


def main() -> None:
    raw_train, raw_test = preprocess.temporal_split(
        preprocess.clean(load_raw(config.raw_path(2024, 1)))
    )
    _, test, table = routes.serving_features(raw_train, raw_test)
    model = joblib.load(config.MODELS_DIR / "model.joblib")
    zones = {z["id"]: z for z in json.loads((ROOT / "services/web/site/zones.json").read_text())}

    frame = test.copy()
    frame["pred"] = model.predict(preprocess.to_records(test))
    frame["err"] = frame["pred"] - frame[config.TARGET]
    frame["band"] = [band(m) for m in frame["trip_distance"]]
    frame["borough"] = [
        zones.get(int(z), {}).get("borough", "Unknown") for z in frame["PULocationID"]
    ]
    frame["hour"] = pd.to_datetime(frame[config.PICKUP_TS]).dt.hour
    frame["daypart"] = pd.cut(
        frame["hour"],
        [-1, 5, 9, 15, 19, 23],
        labels=["night 0-5", "am peak 6-9", "midday 10-15", "pm peak 16-19", "evening 20-23"],
    )
    frame["source"] = [
        table.estimate(int(a), int(b)).source
        for a, b in zip(frame["PULocationID"], frame["DOLocationID"], strict=True)
    ]

    def slice_by(col: str) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for key, part in frame.groupby(col, observed=True):
            if len(part) < 100:
                continue
            m = evaluate(part[config.TARGET], part["pred"].to_numpy())
            out[str(key)] = {
                "trips": float(len(part)),
                "share": round(len(part) / len(frame), 4),
                "rmse": round(m["rmse"], 3),
                "mae": round(m["mae"], 3),
                "bias_min": round(float(part["err"].mean()), 3),
                "mean_actual_min": round(float(part[config.TARGET].mean()), 2),
            }
        return out

    covered = float(
        np.mean(
            [int(p) in {int(k.split("-")[0]) for k in table.pairs} for p in frame["PULocationID"]]
        )
    )
    stats = {
        "test_trips": len(frame),
        "test_period": [str(frame[config.PICKUP_TS].min()), str(frame[config.PICKUP_TS].max())],
        "overall": {
            k: round(v, 3)
            for k, v in evaluate(frame[config.TARGET], frame["pred"].to_numpy()).items()
        },
        "mean_actual_min": round(float(frame[config.TARGET].mean()), 2),
        "within_3_min_share": round(float((frame["err"].abs() <= 3).mean()), 3),
        "within_5_min_share": round(float((frame["err"].abs() <= 5).mean()), 3),
        "by_distance_band": slice_by("band"),
        "by_pickup_borough": slice_by("borough"),
        "by_daypart": slice_by("daypart"),
        "by_distance_source": slice_by("source"),
        "pickup_zones_with_route_history_share": round(covered, 3),
        "observed_routes": len(table.pairs),
        "circuity_factor": table.factor,
    }
    out = ROOT / "reports" / "model_card_stats.json"
    out.write_text(json.dumps(stats, indent=2) + "\n")
    print(json.dumps({k: v for k, v in stats.items() if not k.startswith("by_")}, indent=1))
    for name in ("by_distance_band", "by_pickup_borough", "by_daypart", "by_distance_source"):
        print(name)
        for k, v in stats[name].items():
            print(
                f"  {k:18s} n={int(v['trips']):5d} rmse={v['rmse']:.2f} "
                f"mae={v['mae']:.2f} bias={v['bias_min']:+.2f}"
            )


if __name__ == "__main__":
    main()
