"""Cleaning rules and feature construction, shared by training and serving."""

from typing import cast

import pandas as pd

from greentaxi import config


def add_duration(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out[config.TARGET] = (out[config.DROPOFF_TS] - out[config.PICKUP_TS]).dt.total_seconds() / 60
    return out


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Training-time cleaning: drop outlier trips; keep pickup time for the temporal split."""
    out = add_duration(df)
    keep = out[config.TARGET].between(config.MIN_DURATION, config.MAX_DURATION) & out[
        "trip_distance"
    ].between(config.MIN_DISTANCE, config.MAX_DISTANCE)
    out = out.loc[keep].copy()
    out[config.CATEGORICAL] = out[config.CATEGORICAL].astype(str)
    out["hour"] = out[config.PICKUP_TS].dt.hour
    out["weekday"] = out[config.PICKUP_TS].dt.dayofweek
    return out[[config.PICKUP_TS, *config.FEATURES, config.TARGET]]


def to_records(features: pd.DataFrame) -> list[dict[str, str | float]]:
    """Feature rows as dicts for DictVectorizer; zone ids are always categorical strings."""
    frame = features[config.FEATURES].copy()
    frame[config.CATEGORICAL] = frame[config.CATEGORICAL].astype(str)
    return cast(list[dict[str, str | float]], frame.to_dict(orient="records"))


def temporal_split(
    df: pd.DataFrame, test_fraction: float = config.TEST_FRACTION
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train on the earlier trips, test on the latest ones (no future leakage)."""
    ordered = df.sort_values(config.PICKUP_TS, kind="stable")
    cut = int(len(ordered) * (1 - test_fraction))
    return ordered.iloc[:cut], ordered.iloc[cut:]
