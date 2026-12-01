import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from greentaxi import config, ingest, preprocess, train


def synthetic(n: int = 600, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    pickup = pd.Timestamp("2024-01-01") + pd.to_timedelta(
        np.sort(rng.integers(0, 28 * 1440, n)), "min"
    )
    dist = rng.uniform(0.05, 120, n).round(2)
    minutes = np.clip(dist * 4 + rng.normal(5, 2, n), 0.2, 90)
    return pd.DataFrame(
        {
            config.PICKUP_TS: pickup,
            config.DROPOFF_TS: pickup + pd.to_timedelta(minutes, "min"),
            "PULocationID": rng.integers(1, 20, n).astype("int32"),
            "DOLocationID": rng.integers(1, 20, n).astype("int32"),
            "trip_distance": dist,
        }
    )


def test_clean_applies_rules_and_types() -> None:
    out = preprocess.clean(synthetic())
    assert out[config.TARGET].between(1, 60).all()
    assert out["trip_distance"].between(0.1, 100).all()
    assert out["PULocationID"].map(type).eq(str).all()


def test_clean_does_not_mutate_input() -> None:
    df = synthetic()
    before = df.copy()
    preprocess.clean(df)
    pd.testing.assert_frame_equal(df, before)


def test_temporal_split_is_ordered_and_disjoint() -> None:
    train_df, test_df = preprocess.temporal_split(preprocess.clean(synthetic()))
    assert train_df[config.PICKUP_TS].max() <= test_df[config.PICKUP_TS].min()
    assert len(test_df) > 0


def test_contract_violations_never_land(tmp_path: Path) -> None:
    bad = tmp_path / "bad.parquet"
    synthetic().drop(columns=["trip_distance"]).to_parquet(bad)
    with pytest.raises(ingest.ContractError):
        ingest.ingest(2024, 1, root=tmp_path / "raw", url=bad.as_uri())
    assert not list((tmp_path / "raw").glob("*.parquet"))


def test_ingest_writes_manifest(tmp_path: Path) -> None:
    src = tmp_path / "src.parquet"
    synthetic().to_parquet(src)
    target = ingest.ingest(2024, 1, root=tmp_path / "raw", url=src.as_uri())
    manifest = json.loads(target.with_suffix(".manifest.json").read_text())
    assert manifest["rows"] == 600
    assert manifest["sha256"] == ingest.sha256_of(target)


def test_train_runs_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path}/mlflow.db")
    data = tmp_path / "data.parquet"
    synthetic(1500).to_parquet(data)
    results = train.run(data, 2024, 1, tmp_path / "models", tmp_path / "reports")
    assert results["linear_regression"]["rmse"] < results["mean_baseline"]["rmse"]
    assert (tmp_path / "models" / "model.joblib").exists()
    report = json.loads((tmp_path / "reports" / "train_metrics.json").read_text())
    assert report["best"] in results
