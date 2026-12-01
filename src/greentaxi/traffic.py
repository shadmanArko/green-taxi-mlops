"""Replay realistic or deliberately shifted trips against the API to populate monitoring."""

from pathlib import Path

import click
import pandas as pd
import requests

from greentaxi import config, preprocess
from greentaxi.ingest import load_raw

AIRPORT_ZONES = [1, 132, 138]  # EWR, JFK, LaGuardia: a plausible real-world shift


def sample_trips(data_path: Path, kind: str, n: int, seed: int = config.SEED) -> pd.DataFrame:
    """Baseline = late-January trips (the held-out test period). Shifted = long airport runs."""
    _, test_df = preprocess.temporal_split(preprocess.clean(load_raw(data_path)))
    trips = test_df.sample(min(n, len(test_df)), random_state=seed)[config.FEATURES].copy()
    trips[config.CATEGORICAL] = trips[config.CATEGORICAL].astype(int)
    if kind == "shifted":
        trips["trip_distance"] = (trips["trip_distance"] * 2.5 + 3).clip(upper=100).round(2)
        trips["DOLocationID"] = [AIRPORT_ZONES[i % len(AIRPORT_ZONES)] for i in range(len(trips))]
    elif kind != "baseline":
        raise ValueError("kind must be 'baseline' or 'shifted'")
    return trips.reset_index(drop=True)


def send(trips: pd.DataFrame, url: str, batch_size: int = 100) -> int:
    sent = 0
    for start in range(0, len(trips), batch_size):
        chunk = trips.iloc[start : start + batch_size].to_dict(orient="records")
        resp = requests.post(f"{url}/predict/batch", json={"trips": chunk}, timeout=30)
        resp.raise_for_status()
        sent += len(chunk)
    return sent


@click.command()
@click.option("--kind", type=click.Choice(["baseline", "shifted"]), default="baseline")
@click.option("-n", "--count", type=int, default=500, show_default=True)
@click.option("--url", default="http://127.0.0.1:8000", show_default=True)
@click.option("--month", type=click.IntRange(1, 12), default=1)
def main(kind: str, count: int, url: str, month: int) -> None:
    trips = sample_trips(config.raw_path(2024, month), kind, count)
    click.echo(f"sent {send(trips, url)} {kind} trips to {url}")


if __name__ == "__main__":
    main()
