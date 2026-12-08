"""Replay realistic or deliberately shifted routes against the API to populate monitoring."""

import time
from pathlib import Path

import click
import pandas as pd
import requests

from greentaxi import config, preprocess
from greentaxi.ingest import load_raw

AIRPORT_ZONES = [1, 132, 138]  # EWR, JFK, LaGuardia: a plausible real-world shift


def sample_trips(data_path: Path, kind: str, n: int, seed: int = config.SEED) -> pd.DataFrame:
    """Zone pairs plus the real pickup hour and weekday (the API derives distance).

    Baseline = late-January trips (the held-out test period). Shifted = the same pickups at the same
    times, but every trip ends at an airport.
    """
    _, test_df = preprocess.temporal_split(preprocess.clean(load_raw(data_path)))
    cols = [*config.CATEGORICAL, "hour", "weekday"]
    trips = test_df.sample(min(n, len(test_df)), random_state=seed)[cols].copy().astype(int)
    if kind == "shifted":
        trips["DOLocationID"] = [AIRPORT_ZONES[i % len(AIRPORT_ZONES)] for i in range(len(trips))]
    elif kind != "baseline":
        raise ValueError("kind must be 'baseline' or 'shifted'")
    return trips.reset_index(drop=True)


def send(trips: pd.DataFrame, url: str, rate: float = 0.0, retries: int = 5) -> int:
    """One /predict/route call per trip, the way the web UI does it.

    `rate` caps requests per second (0 = as fast as possible). The public site rate-limits
    predictions per visitor (nginx answers 429), so a 429 is waited out and retried, not fatal.
    """
    gap = 1.0 / rate if rate > 0 else 0.0
    sent = 0
    with requests.Session() as session:
        for row in trips.to_dict(orient="records"):
            for attempt in range(retries + 1):
                started = time.monotonic()
                resp = session.post(f"{url}/predict/route", json=row, timeout=30)
                if resp.status_code != 429 or attempt == retries:
                    break
                time.sleep(float(resp.headers.get("Retry-After", 2**attempt)))
            resp.raise_for_status()
            sent += 1
            if gap:
                time.sleep(max(0.0, gap - (time.monotonic() - started)))
    return sent


@click.command()
@click.option("--kind", type=click.Choice(["baseline", "shifted"]), default="baseline")
@click.option("-n", "--count", type=int, default=500, show_default=True)
@click.option("--url", default="http://127.0.0.1:8000", show_default=True)
@click.option("--month", type=click.IntRange(1, 12), default=1)
@click.option(
    "--rate",
    type=float,
    default=0.0,
    show_default=True,
    help="max requests per second (0 = unlimited); use ~4 against the public site",
)
def main(kind: str, count: int, url: str, month: int, rate: float) -> None:
    trips = sample_trips(config.raw_path(2024, month), kind, count)
    click.echo(f"sent {send(trips, url, rate)} {kind} trips to {url}")


if __name__ == "__main__":
    main()
