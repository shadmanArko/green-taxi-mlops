import json
from pathlib import Path

import numpy as np
import pandas as pd

from greentaxi import drift
from tests.test_pipeline import synthetic


def frame(n: int, seed: int, shift: bool = False) -> pd.DataFrame:
    df = synthetic(n, seed)[["PULocationID", "DOLocationID", "trip_distance"]].copy()
    df["trip_distance"] = df["trip_distance"].clip(upper=20)
    if shift:
        df["trip_distance"] = df["trip_distance"] * 2.5 + 3
    df["prediction"] = df["trip_distance"] * 3.5 + 5
    rng = np.random.default_rng(seed)
    df["hour"] = rng.integers(0, 24, len(df))
    df["weekday"] = rng.integers(0, 7, len(df))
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


def test_load_current_reads_api_log_and_derives_missing_time(tmp_path: Path) -> None:
    log = tmp_path / "requests.jsonl"
    rows = [
        # logged with pickup time
        '{"ts":"2026-12-01T15:00:00+00:00","PULocationID":1,"DOLocationID":2,"trip_distance":1.5,'
        '"hour":9,"weekday":2,"prediction":9.0,"model_version":"1"}',
        # logged before pickup time existed: 15:00 UTC on a Tuesday is 10:00 in New York
        '{"ts":"2026-12-01T15:00:00+00:00","PULocationID":1,"DOLocationID":2,"trip_distance":1.5,'
        '"prediction":9.0,"model_version":"1"}',
    ]
    log.write_text("\n".join(rows) + "\n")
    df = drift.load_current(log)
    assert list(df.columns) == [
        "PULocationID", "DOLocationID", "trip_distance", "hour", "weekday", "prediction",
    ]  # fmt: skip
    assert df["PULocationID"].iloc[0] == "1"
    assert df["hour"].tolist() == [9.0, 10.0] and df["weekday"].tolist() == [2.0, 1.0]
    assert drift.load_current(tmp_path / "missing.jsonl").empty


def test_time_columns_are_reported_but_do_not_count_towards_drift(tmp_path: Path) -> None:
    reference = frame(3000, 1)
    current = frame(1000, 2)
    current["hour"] = 3  # everyone suddenly rides at 03:00
    s = drift.analyse(reference, current, tmp_path / "r.html")
    assert s.columns["hour"]["drifted"] and not s.columns["hour"]["counts"]
    assert s.columns["trip_distance"]["counts"] and not s.columns["trip_distance"]["drifted"]
    assert not s.drift_detected and s.drift_share == 0.0


def test_trim_log_keeps_newest_lines(tmp_path: Path) -> None:
    log = tmp_path / "r.jsonl"
    log.write_text("\n".join(str(i) for i in range(10)) + "\n")
    assert drift.trim_log(log, 4) == 6
    assert log.read_text().split() == ["6", "7", "8", "9"]
    assert drift.trim_log(log, 4) == 0  # already small enough
    assert drift.trim_log(tmp_path / "missing", 4) == 0


def test_an_empty_or_blank_request_log_means_insufficient_data_not_a_crash(tmp_path: Path) -> None:
    for content in ("", "\n", "  \n\n"):
        log = tmp_path / "r.jsonl"
        log.write_text(content)
        current = drift.load_current(log)
        assert current.empty
        summary = drift.analyse(frame(3000, 1), current, tmp_path / "r.html")
        assert summary.status == "insufficient_data" and not summary.drift_detected


def test_completed_runs_are_appended_to_history(tmp_path: Path) -> None:
    history = tmp_path / "h.jsonl"
    stable = drift.analyse(frame(3000, 1), frame(1000, 2), None)
    shifted = drift.analyse(frame(3000, 1), frame(1000, 2, shift=True), None)
    waiting = drift.analyse(frame(3000, 1), frame(50, 2), None)
    assert drift.append_history(stable, history)
    assert drift.append_history(shifted, history)
    assert not drift.append_history(waiting, history)  # not enough data: nothing to plot
    runs = [json.loads(line) for line in history.read_text().splitlines()]
    assert [r["drift_detected"] for r in runs] == [False, True]
    assert runs[1]["scores"]["trip_distance"] > 0.2 and runs[1]["current_rows"] == 1000


def test_history_is_capped(tmp_path: Path) -> None:
    history = tmp_path / "h.jsonl"
    summary = drift.analyse(frame(3000, 1), frame(1000, 2), None)
    for _ in range(5):
        drift.append_history(summary, history, keep=3)
    assert len(history.read_text().splitlines()) == 3
