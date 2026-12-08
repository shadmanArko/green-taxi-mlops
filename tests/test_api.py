import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from greentaxi import api

GOOD = {"PULocationID": 43, "DOLocationID": 237, "trip_distance": 2.4}


class Fake:
    def predict(self, x: list[dict[str, object]]) -> list[float]:
        return [10.0 + float(r["trip_distance"]) for r in x]  # type: ignore[arg-type]


def make(tmp_path: Path, version: str = "1") -> TestClient:
    loaded = api.LoadedModel(Fake(), "green-taxi-ride-duration", version)
    return TestClient(api.create_app(lambda: loaded, tmp_path / "log.jsonl"))


def test_predict_returns_minutes_and_model_version(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        r = c.post("/predict", json=GOOD)
    assert r.status_code == 200
    assert r.json()["duration_minutes"] == 12.4
    assert r.json()["model_version"] == "1"


def test_batch_and_prediction_log(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        r = c.post("/predict/batch", json={"trips": [GOOD, GOOD]})
    assert r.json()["predictions"] == [12.4, 12.4]
    rows = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert len(rows) == 2 and rows[0]["prediction"] == 12.4 and rows[0]["model_version"] == "1"


@pytest.mark.parametrize(
    "bad",
    [
        {**GOOD, "trip_distance": 0},
        {**GOOD, "trip_distance": 1000},
        {**GOOD, "PULocationID": 0},
        {**GOOD, "DOLocationID": 999},
        {**GOOD, "extra": 1},
        {"PULocationID": 1},
    ],
)
def test_invalid_requests_are_rejected_and_not_logged(
    tmp_path: Path, bad: dict[str, object]
) -> None:
    with make(tmp_path) as c:
        assert c.post("/predict", json=bad).status_code == 422
    assert not (tmp_path / "log.jsonl").exists()


def test_empty_and_oversized_batches_rejected(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert c.post("/predict/batch", json={"trips": []}).status_code == 422
        assert c.post("/predict/batch", json={"trips": [GOOD] * 1001}).status_code == 422


def test_internal_errors_are_not_leaked(tmp_path: Path) -> None:
    class Boom:
        def predict(self, x: object) -> list[float]:
            raise RuntimeError("secret internal path /srv/x")

    app = api.create_app(lambda: api.LoadedModel(Boom(), "m", "1"), tmp_path / "l.jsonl")
    with TestClient(app) as c:
        r = c.post("/predict", json=GOOD)
        assert r.status_code == 500
        assert "secret" not in r.text
        assert "taxi_prediction_errors_total 1.0" in c.get("/metrics").text


def test_health_ready_model_and_metrics(tmp_path: Path) -> None:
    with make(tmp_path, "7") as c:
        assert c.get("/health").json() == {"status": "ok"}
        assert c.get("/ready").json()["model_version"] == "7"
        assert c.get("/model").json()["version"] == "7"
        c.post("/predict", json=GOOD)
        text = c.get("/metrics").text
    assert 'taxi_api_requests_total{method="POST",path="/predict",status="200"} 1.0' in text
    assert 'taxi_model_info{name="green-taxi-ride-duration",version="7"} 1.0' in text
    assert "taxi_prediction_minutes_count 1.0" in text


def test_not_ready_without_model() -> None:
    def fail() -> api.LoadedModel:
        raise RuntimeError("no model")

    with TestClient(api.create_app(fail)) as c:
        assert c.get("/ready").status_code == 503
        assert c.get("/health").status_code == 200


def test_hot_reload_picks_up_new_champion() -> None:
    versions = iter(["1", "2", "2"])
    store = api.ModelStore(lambda: api.LoadedModel(Fake(), "m", next(versions)), reload_seconds=0)
    first = store.get()
    second = store.get()
    assert first is not None and second is not None
    assert (first.version, second.version) == ("1", "2")


def test_failed_reload_keeps_serving_current_model() -> None:
    calls = {"n": 0}

    def loader() -> api.LoadedModel:
        calls["n"] += 1
        if calls["n"] > 1:
            raise RuntimeError("registry down")
        return api.LoadedModel(Fake(), "m", "1")

    store = api.ModelStore(loader, reload_seconds=0)
    store.get()
    kept = store.get()
    assert kept is not None and kept.version == "1"


def test_registry_loader_falls_back_to_local_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import joblib

    joblib.dump(Fake(), tmp_path / "m.joblib")
    monkeypatch.setenv("MODEL_PATH", str(tmp_path / "m.joblib"))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path}/empty.db")
    loaded = api.load_champion()
    assert loaded.version == "local"


def test_unwritable_prediction_log_does_not_break_serving(tmp_path: Path) -> None:
    loaded = api.LoadedModel(Fake(), "m", "1")
    broken = tmp_path / "log.jsonl"
    broken.mkdir()  # a directory: opening it for append raises IsADirectoryError (an OSError)
    with TestClient(api.create_app(lambda: loaded, broken)) as c:
        assert c.post("/predict", json=GOOD).status_code == 200
        assert "taxi_prediction_log_errors_total 1.0" in c.get("/metrics").text


def test_drift_metrics_and_endpoints(tmp_path: Path) -> None:
    summary = tmp_path / "s.json"
    report = tmp_path / "r.html"
    summary.write_text(
        json.dumps(
            {
                "drift_detected": True,
                "drift_share": 0.75,
                "current_rows": 900,
                "generated_at": "2026-12-01T10:00:00+00:00",
                "columns": {"trip_distance": {"score": 5.8}},
            }
        )
    )
    report.write_text("<html>report</html>")
    loaded = api.LoadedModel(Fake(), "m", "1")
    app = api.create_app(lambda: loaded, None, drift_summary=summary, drift_report=report)
    with TestClient(app) as c:
        text = c.get("/metrics").text
        assert "taxi_drift_detected 1.0" in text
        assert 'taxi_drift_score{column="trip_distance"} 5.8' in text
        assert c.get("/monitoring/drift").json()["drift_share"] == 0.75
        assert "report" in c.get("/monitoring/drift/report").text


def test_drift_endpoints_404_before_first_run(tmp_path: Path) -> None:
    loaded = api.LoadedModel(Fake(), "m", "1")
    app = api.create_app(lambda: loaded, None, drift_summary=tmp_path / "none.json")
    with TestClient(app) as c:
        assert c.get("/monitoring/drift").status_code == 404
        assert c.get("/monitoring/drift/report").status_code == 404
        assert "taxi_drift" not in c.get("/metrics").text
        assert c.get("/monitoring/drift/history").json() == []


def test_drift_history_endpoint(tmp_path: Path) -> None:
    history = tmp_path / "h.jsonl"
    runs = [{"generated_at": f"2026-12-0{i}T00:00:00+00:00", "drift_share": i / 4} for i in (1, 2)]
    history.write_text("\n".join(json.dumps(r) for r in runs) + "\nnot json\n")
    loaded = api.LoadedModel(Fake(), "m", "1")
    app = api.create_app(lambda: loaded, None, drift_history=history)
    with TestClient(app) as c:
        assert c.get("/monitoring/drift/history").json() == runs  # bad line skipped, oldest first


def test_given_time_is_used_logged_and_echoed(tmp_path: Path) -> None:
    seen: list[dict[str, object]] = []

    class Spy:
        def predict(self, x: list[dict[str, object]]) -> list[float]:
            seen.extend(x)
            return [10.0 for _ in x]

    loaded = api.LoadedModel(Spy(), "m", "1")
    app = api.create_app(lambda: loaded, tmp_path / "log.jsonl")
    with TestClient(app) as c:
        r = c.post("/predict", json={**GOOD, "hour": 8, "weekday": 1})
    assert r.status_code == 200
    assert (seen[0]["hour"], seen[0]["weekday"]) == (8, 1)
    row = json.loads((tmp_path / "log.jsonl").read_text().splitlines()[0])
    assert (row["hour"], row["weekday"]) == (8, 1)


def test_missing_time_means_now_in_new_york_and_is_logged(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert c.post("/predict", json=GOOD).status_code == 200
    row = json.loads((tmp_path / "log.jsonl").read_text().splitlines()[0])
    assert 0 <= row["hour"] <= 23 and 0 <= row["weekday"] <= 6


def test_time_must_be_complete_and_in_range(tmp_path: Path) -> None:
    with make(tmp_path) as c:
        assert c.post("/predict", json={**GOOD, "hour": 8}).status_code == 422  # weekday missing
        assert c.post("/predict", json={**GOOD, "weekday": 2}).status_code == 422  # hour missing
        assert c.post("/predict", json={**GOOD, "hour": 24, "weekday": 2}).status_code == 422
        assert c.post("/predict", json={**GOOD, "hour": 8, "weekday": 7}).status_code == 422
        assert c.post("/predict", json={**GOOD, "hour": -1, "weekday": 0}).status_code == 422
    assert not (tmp_path / "log.jsonl").exists()


def test_resolve_time_prefers_the_given_time() -> None:
    assert api.resolve_time(17, 4) == (17, 4, "given")
    hour, weekday, source = api.resolve_time(None, None)
    assert source == "now" and 0 <= hour <= 23 and 0 <= weekday <= 6
