from pathlib import Path

import pandas as pd

from greentaxi import drift
from tests.test_pipeline import synthetic


def frame(n: int, seed: int, shift: bool = False) -> pd.DataFrame:
    df = synthetic(n, seed)[["PULocationID", "DOLocationID", "trip_distance"]].copy()
    df["trip_distance"] = df["trip_distance"].clip(upper=20)
    if shift:
        df["trip_distance"] = df["trip_distance"] * 2.5 + 3
    df["prediction"] = df["trip_distance"] * 3.5 + 5
    return df


def test_no_drift_on_same_distribution(tmp_path: Path) -> None:
    s = drift.analyse(frame(3000, 1), frame(1000, 2), tmp_path / "r.html")
    assert s.status == "ok" and not s.drift_detected
    assert (tmp_path / "r.html").stat().st_size > 10_000


def test_drift_detected_on_shifted_batch(tmp_path: Path) -> None:
    s = drift.analyse(frame(3000, 1), frame(1000, 2, shift=True), tmp_path / "r.html")
    assert s.drift_detected
    assert s.columns["trip_distance"]["drifted"] and s.columns["prediction"]["drifted"]


def test_too_few_rows_is_not_judged(tmp_path: Path) -> None:
    s = drift.analyse(frame(3000, 1), frame(50, 2, shift=True), tmp_path / "r.html")
    assert s.status == "insufficient_data" and not s.drift_detected
    assert not (tmp_path / "r.html").exists()


def test_load_current_reads_api_log(tmp_path: Path) -> None:
    log = tmp_path / "requests.jsonl"
    log.write_text(
        '{"ts":"t","PULocationID":1,"DOLocationID":2,"trip_distance":1.5,"prediction":9.0,"model_version":"1"}\n'
    )
    df = drift.load_current(log)
    assert list(df.columns) == ["PULocationID", "DOLocationID", "trip_distance", "prediction"]
    assert df["PULocationID"].iloc[0] == "1"
    assert drift.load_current(tmp_path / "missing.jsonl").empty


def test_trim_log_keeps_newest_lines(tmp_path: Path) -> None:
    log = tmp_path / "r.jsonl"
    log.write_text("\n".join(str(i) for i in range(10)) + "\n")
    assert drift.trim_log(log, 4) == 6
    assert log.read_text().split() == ["6", "7", "8", "9"]
    assert drift.trim_log(log, 4) == 0  # already small enough
    assert drift.trim_log(tmp_path / "missing", 4) == 0
