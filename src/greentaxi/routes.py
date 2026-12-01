"""Typical road distance between two taxi zones, so users never type a distance.

Two sources, best first:
1. **observed**: the median metered `trip_distance` of past trips on that exact (pickup, dropoff)
   pair, if at least `MIN_TRIPS` exist. This is real road distance and captures bridges, one-way
   streets and detours.
2. **estimated**: straight-line distance between the zone centroids (TLC zone shapefile) times a
   circuity factor learned from the observed pairs.

The table is built from the *training* split only, so evaluating the model on the test split with
these distances is an honest picture of serving accuracy (no peeking).
"""

import json
import math
import os
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import click
import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import KFold

from greentaxi import config, preprocess
from greentaxi.ingest import load_raw
from greentaxi.metrics import evaluate

MIN_TRIPS = 5
FOLDS = 5
MIN_MILES = 0.3  # a trip between two points in the same zone is still not zero miles
ROUTES_PATH = Path(os.getenv("ROUTES_PATH", str(config.MODELS_DIR / "route_distances.json")))
EVAL_PATH = config.REPORTS_DIR / "route_eval.json"


@cache
def centroids() -> dict[int, tuple[float, float]]:
    raw = json.loads(resources.files("greentaxi").joinpath("zone_centroids.json").read_text())
    return {int(k): (v[0], v[1]) for k, v in raw.items()}


def straight_miles(pu: int, do: int) -> float | None:
    """None when a zone has no geometry (TLC ids 264/265 are 'Unknown')."""
    c = centroids()
    if pu not in c or do not in c:
        return None
    return math.dist(c[pu], c[do])


@dataclass(frozen=True)
class RouteDistance:
    miles: float
    source: Literal["observed", "estimated"]
    trips: int  # supporting trips for "observed", else 0


class RouteDistances:
    def __init__(
        self,
        pairs: dict[str, tuple[float, int]],
        factor: float,
        same_zone: float,
        fallback: float = 2.0,
    ):
        self.pairs, self.factor, self.same_zone, self.fallback = pairs, factor, same_zone, fallback

    @classmethod
    def build(cls, train_df: pd.DataFrame) -> "RouteDistances":
        df = train_df.assign(
            pu=train_df["PULocationID"].astype(int), do=train_df["DOLocationID"].astype(int)
        )
        grouped = df.groupby(["pu", "do"])["trip_distance"].agg(["median", "count"]).reset_index()
        solid = grouped[grouped["count"] >= MIN_TRIPS]
        pairs = {
            f"{r.pu}-{r.do}": (round(float(r.median), 3), int(r.count)) for r in solid.itertuples()
        }
        # Circuity: how much longer the road is than the straight line, from well-observed pairs.
        ratios = [
            med / line
            for pu, do, med in zip(solid["pu"], solid["do"], solid["median"], strict=True)
            if pu != do and (line := straight_miles(int(pu), int(do))) is not None and line > 0.5
        ]
        factor = float(pd.Series(ratios).median()) if ratios else 1.3
        same = solid[solid["pu"] == solid["do"]]["median"]
        same_zone = float(same.median()) if len(same) else 0.8
        fallback = float(df["trip_distance"].median())
        return cls(pairs, round(factor, 4), round(same_zone, 3), round(fallback, 3))

    def estimate(self, pu: int, do: int) -> RouteDistance:
        hit = self.pairs.get(f"{pu}-{do}")
        if hit:
            return RouteDistance(hit[0], "observed", hit[1])
        if pu == do:
            return RouteDistance(self.same_zone, "estimated", 0)
        line = straight_miles(pu, do)
        if line is None:  # unknown zone: the typical trip is the least-wrong guess
            return RouteDistance(self.fallback, "estimated", 0)
        return RouteDistance(round(max(MIN_MILES, line * self.factor), 3), "estimated", 0)

    def to_json(self) -> str:
        return json.dumps(
            {
                "factor": self.factor,
                "same_zone_miles": self.same_zone,
                "fallback_miles": self.fallback,
                "min_trips": MIN_TRIPS,
                "pairs": {k: list(v) for k, v in self.pairs.items()},
            },
            separators=(",", ":"),
        )

    @classmethod
    def load(cls, path: Path = ROUTES_PATH) -> "RouteDistances":
        raw: dict[str, Any] = json.loads(path.read_text())
        pairs = {k: (float(v[0]), int(v[1])) for k, v in raw["pairs"].items()}
        return cls(
            pairs, float(raw["factor"]), float(raw["same_zone_miles"]), float(raw["fallback_miles"])
        )


def table_distances(table: RouteDistances, frame: pd.DataFrame) -> list[float]:
    return [
        table.estimate(int(a), int(b)).miles
        for a, b in zip(frame["PULocationID"], frame["DOLocationID"], strict=True)
    ]


def oof_route_distances(train_df: pd.DataFrame, folds: int = FOLDS) -> np.ndarray:
    """Route distance for every training row from a table that never saw that row.

    A row's own metered distance would otherwise sit inside its pair median (obviously so for
    pairs with ~5 trips), teaching the model a precision it will not have at serving time.
    """
    out = np.zeros(len(train_df))
    for fit_idx, hold_idx in KFold(folds, shuffle=True, random_state=config.SEED).split(train_df):
        table = RouteDistances.build(train_df.iloc[fit_idx])
        out[hold_idx] = table_distances(table, train_df.iloc[hold_idx])
    return out


def serving_features(
    train_df: pd.DataFrame, test_df: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame, RouteDistances]:
    """Features exactly as the API will see them: `trip_distance` is the route distance.

    Train rows get out-of-fold route distances; test rows get the table built on the whole
    train split (that table is also what gets served).
    """
    table = RouteDistances.build(train_df)
    train_route = train_df.assign(trip_distance=oof_route_distances(train_df))
    test_route = test_df.assign(trip_distance=table_distances(table, test_df))
    return train_route, test_route, table


def evaluate_with_routes(model_path: Path, data_path: Path) -> dict[str, dict[str, float]]:
    """Score the served model with route distances (as users get) and with true metered ones."""
    raw_train, raw_test = preprocess.temporal_split(preprocess.clean(load_raw(data_path)))
    _, test_route, table = serving_features(raw_train, raw_test)
    model = joblib.load(model_path)
    y = raw_test[config.TARGET]
    results = {
        "route_distance": evaluate(y, model.predict(preprocess.to_records(test_route))),
        "true_metered_distance": evaluate(y, model.predict(preprocess.to_records(raw_test))),
    }
    observed = [
        table.estimate(int(a), int(b)).source == "observed"
        for a, b in zip(raw_test["PULocationID"], raw_test["DOLocationID"], strict=True)
    ]
    results["route_distance"]["observed_pair_share"] = float(sum(observed) / len(observed))
    return results


@click.command()
@click.option("--year", type=int, default=2024)
@click.option("--month", type=click.IntRange(1, 12), default=1)
def main(year: int, month: int) -> None:
    results = evaluate_with_routes(config.MODELS_DIR / "model.joblib", config.raw_path(year, month))
    EVAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVAL_PATH.write_text(json.dumps(results, indent=2) + "\n")
    for name, m in results.items():
        click.echo(f"{name:24s} " + " ".join(f"{k}={v:.3f}" for k, v in m.items()))


if __name__ == "__main__":
    main()
