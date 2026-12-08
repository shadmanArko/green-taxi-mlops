"""Prediction API: serves the MLflow @champion (hot-reloaded), logs requests, exposes metrics."""

import json
import logging
import os
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import Collector

from greentaxi import config, preprocess
from greentaxi.routes import ROUTES_PATH, RouteDistances
from greentaxi.schemas import (
    BatchPrediction,
    BatchRequest,
    DistanceEstimate,
    Prediction,
    RoutePrediction,
    RouteRequest,
    TimeSource,
    TripFeatures,
)

log = logging.getLogger("greentaxi.api")
NEW_YORK = ZoneInfo("America/New_York")  # the TLC timestamps the model learned from are local time


def resolve_time(hour: int | None, weekday: int | None) -> tuple[int, int, TimeSource]:
    """The pickup time to use: what the caller gave, else right now in New York."""
    if hour is not None and weekday is not None:
        return hour, weekday, "given"
    now = datetime.now(NEW_YORK)
    return now.hour, now.weekday(), "now"


RELOAD_SECONDS = 30.0


class Predictor(Protocol):
    def predict(self, x: Any) -> Any: ...


@dataclass(frozen=True)
class LoadedModel:
    predictor: Predictor
    name: str
    version: str


def load_champion() -> LoadedModel:
    """Registry @champion first; fall back to the packaged models/model.joblib."""
    try:
        uri = os.getenv("MLFLOW_TRACKING_URI")
        if uri:
            import mlflow
            from mlflow import MlflowClient

            mlflow.set_tracking_uri(uri)
            mv = MlflowClient().get_model_version_by_alias(config.REGISTERED_MODEL, "champion")
            model = mlflow.sklearn.load_model(f"models:/{config.REGISTERED_MODEL}@champion")
            return LoadedModel(model, config.REGISTERED_MODEL, str(mv.version))
    except Exception:
        log.warning("registry unavailable, falling back to local artifact", exc_info=True)
    path = Path(os.getenv("MODEL_PATH", str(config.MODELS_DIR / "model.joblib")))
    return LoadedModel(joblib.load(path), "local-artifact", "local")


class ModelStore:
    """Holds the current model and swaps it when the registry alias moves."""

    def __init__(self, loader: Callable[[], LoadedModel], reload_seconds: float = RELOAD_SECONDS):
        self._loader = loader
        self._reload_seconds = reload_seconds
        self._lock = threading.Lock()
        self._loaded: LoadedModel | None = None
        self._checked = 0.0

    def get(self) -> LoadedModel | None:
        now = time.monotonic()
        if self._loaded is None or now - self._checked > self._reload_seconds:
            with self._lock:
                if self._loaded is None or time.monotonic() - self._checked > self._reload_seconds:
                    self._checked = time.monotonic()
                    try:
                        fresh = self._loader()
                        if self._loaded is None or fresh.version != self._loaded.version:
                            log.info("serving %s v%s", fresh.name, fresh.version)
                            self._loaded = fresh
                    except Exception:
                        log.exception("model load failed; keeping current model")
        return self._loaded


class PredictionLog:
    """Append-only JSONL of every served prediction, consumed by the drift job."""

    def __init__(self, path: Path | None):
        self._path = path
        self._lock = threading.Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, rows: list[TripFeatures], preds: list[float], model: LoadedModel) -> None:
        if not self._path:
            return
        ts = datetime.now(UTC).isoformat()
        lines = [
            json.dumps(
                {"ts": ts, **r.model_dump(), "prediction": p, "model_version": model.version}
            )
            for r, p in zip(rows, preds, strict=True)
        ]
        with self._lock, self._path.open("a") as fh:
            fh.write("\n".join(lines) + "\n")


class DriftCollector(Collector):
    """Exposes the latest drift summary (written by the drift job) at scrape time."""

    def __init__(self, summary_path: Path | None):
        self._path = summary_path

    def collect(self) -> Any:
        summary = self._read()
        if summary is None:
            return
        yield GaugeMetricFamily(
            "taxi_drift_detected",
            "1 if dataset drift was detected",
            float(summary["drift_detected"]),
        )
        yield GaugeMetricFamily(
            "taxi_drift_share", "Share of drifted columns", float(summary["drift_share"])
        )
        yield GaugeMetricFamily(
            "taxi_drift_current_rows",
            "Rows in the latest drift window",
            float(summary["current_rows"]),
        )
        yield GaugeMetricFamily(
            "taxi_drift_last_run_timestamp_seconds",
            "Unix time of the latest drift run",
            datetime.fromisoformat(summary["generated_at"]).timestamp(),
        )
        scores = GaugeMetricFamily("taxi_drift_score", "Per-column drift score", labels=["column"])
        for column, info in summary.get("columns", {}).items():
            scores.add_metric([column], float(info["score"]))
        yield scores

    def _read(self) -> dict[str, Any] | None:
        if not self._path or not self._path.exists():
            return None
        try:
            data: dict[str, Any] = json.loads(self._path.read_text())
            return data
        except (OSError, ValueError, KeyError):
            return None


def read_history(path: Path, last_n: int = 200) -> list[dict[str, Any]]:
    """Most recent drift runs (written by the drift job), oldest first. Bad lines are skipped."""
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text().splitlines()[-last_n:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        self.requests = Counter(
            "taxi_api_requests_total",
            "HTTP requests",
            ["method", "path", "status"],
            registry=self.registry,
        )
        self.latency = Histogram(
            "taxi_api_request_seconds",
            "Request latency",
            ["path"],
            buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
            registry=self.registry,
        )
        self.predictions = Histogram(
            "taxi_prediction_minutes",
            "Predicted durations",
            buckets=(2, 5, 8, 10, 15, 20, 30, 45, 60, 90),
            registry=self.registry,
        )
        self.errors = Counter(
            "taxi_prediction_errors_total", "Failed predictions", registry=self.registry
        )
        self.log_errors = Counter(
            "taxi_prediction_log_errors_total", "Failed log writes", registry=self.registry
        )
        self.version: str | None = None
        self.model_info = Gauge(
            "taxi_model_info",
            "Serving model (value is always 1)",
            ["name", "version"],
            registry=self.registry,
        )

    def set_model(self, model: LoadedModel) -> None:
        self.model_info.clear()
        self.version = model.version
        self.model_info.labels(model.name, model.version).set(1)


def create_app(
    loader: Callable[[], LoadedModel] = load_champion,
    log_path: Path | None = None,
    reload_seconds: float = RELOAD_SECONDS,
    drift_summary: Path | None = None,
    drift_report: Path | None = None,
    drift_history: Path | None = None,
    routes: RouteDistances | None = None,
) -> FastAPI:
    store = ModelStore(loader, reload_seconds)
    metrics = Metrics()
    pred_log = PredictionLog(log_path)
    drift = DriftCollector(drift_summary)
    metrics.registry.register(drift)

    @asynccontextmanager
    async def lifespan(_: FastAPI):  # type: ignore[no-untyped-def]
        if (model := store.get()) is not None:
            metrics.set_model(model)
        yield

    app = FastAPI(
        title="Green Taxi Trip Duration API",
        version="0.1.0",
        description=(
            "Estimates the duration of a *completed* NYC Green Taxi trip. `trip_distance` is the "
            "taximeter distance and is not known at pickup: this is a historical-replay estimator."
        ),
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def observe(request: Request, call_next: Callable[[Request], Any]) -> Response:
        start = time.perf_counter()
        status = 500
        try:
            response: Response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = route.path if route else "unmatched"
            metrics.requests.labels(request.method, path, str(status)).inc()
            metrics.latency.labels(path).observe(time.perf_counter() - start)

    def current() -> LoadedModel:
        model = store.get()
        if model is None:
            raise HTTPException(503, "model not loaded")
        if metrics.version != model.version:
            metrics.set_model(model)
        return model

    def with_time(trip: TripFeatures) -> TripFeatures:
        hour, weekday, _ = resolve_time(trip.hour, trip.weekday)
        return trip.model_copy(update={"hour": hour, "weekday": weekday})

    def run(rows: list[TripFeatures], model: LoadedModel) -> list[float]:
        rows = [with_time(r) for r in rows]  # log and score exactly the time that was used
        try:
            frame = pd.DataFrame([r.model_dump() for r in rows])
            preds = [float(p) for p in model.predictor.predict(preprocess.to_records(frame))]
        except Exception:
            metrics.errors.inc()
            log.exception("prediction failed")
            raise HTTPException(500, "prediction failed") from None  # no internals in responses
        for p in preds:
            metrics.predictions.observe(p)
        try:
            pred_log.write(rows, preds, model)
        except OSError:
            metrics.log_errors.inc()  # monitoring must never break serving
            log.exception("prediction log write failed")
        return preds

    @app.get("/health", summary="Liveness")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", summary="Readiness: a model is loaded")
    def ready() -> dict[str, str]:
        model = current()
        return {"status": "ready", "model_version": model.version}

    @app.get("/model", summary="Which model is serving")
    def model_info() -> dict[str, str]:
        model = current()
        return {"name": model.name, "version": model.version, "target": config.TARGET + "_minutes"}

    @app.post("/predict", response_model=Prediction)
    def predict(trip: TripFeatures) -> Prediction:
        model = current()
        (pred,) = run([trip], model)
        return Prediction(
            duration_minutes=round(pred, 2), model_name=model.name, model_version=model.version
        )

    def route_distance(pu: int, do: int, override: float | None = None) -> DistanceEstimate:
        if override is not None:
            return DistanceEstimate(
                distance_miles=override, distance_source="override", route_trips=0
            )
        if routes is None:
            raise HTTPException(503, "route distances not available")
        found = routes.estimate(pu, do)
        return DistanceEstimate(
            distance_miles=found.miles, distance_source=found.source, route_trips=found.trips
        )

    @app.get("/distance", response_model=DistanceEstimate, summary="Typical road distance")
    def distance(
        pickup: int = Query(ge=1, le=265), dropoff: int = Query(ge=1, le=265)
    ) -> DistanceEstimate:
        return route_distance(pickup, dropoff)

    @app.post("/predict/route", response_model=RoutePrediction, summary="Predict from zones only")
    def predict_route(body: RouteRequest) -> RoutePrediction:
        dist = route_distance(body.PULocationID, body.DOLocationID, body.trip_distance)
        model = current()
        hour, weekday, time_source = resolve_time(body.hour, body.weekday)
        trip = TripFeatures(
            PULocationID=body.PULocationID,
            DOLocationID=body.DOLocationID,
            trip_distance=dist.distance_miles,
            hour=hour,
            weekday=weekday,
        )
        (pred,) = run([trip], model)
        return RoutePrediction(
            duration_minutes=round(pred, 2),
            model_name=model.name,
            model_version=model.version,
            hour=hour,
            weekday=weekday,
            time_source=time_source,
            **dist.model_dump(),
        )

    @app.post("/predict/batch", response_model=BatchPrediction)
    def predict_batch(body: BatchRequest) -> BatchPrediction:
        model = current()
        preds = run(body.trips, model)
        return BatchPrediction(
            predictions=[round(p, 2) for p in preds],
            model_name=model.name,
            model_version=model.version,
        )

    @app.get("/monitoring/drift", summary="Latest drift summary")
    def drift_summary_endpoint() -> dict[str, Any]:
        summary = drift._read()
        if summary is None:
            raise HTTPException(404, "no drift run yet")
        return summary

    @app.get("/monitoring/drift/history", summary="Completed drift runs, oldest first")
    def drift_history_endpoint() -> list[dict[str, Any]]:
        return read_history(drift_history) if drift_history else []

    @app.get("/monitoring/drift/report", summary="Latest Evidently HTML report")
    def drift_report_endpoint() -> FileResponse:
        if not drift_report or not drift_report.exists():
            raise HTTPException(404, "no drift report yet")
        return FileResponse(drift_report, media_type="text/html")

    @app.get("/metrics", include_in_schema=False)
    def prometheus() -> Response:
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse({"detail": "internal error"}, status_code=500)

    return app


def app_from_env() -> FastAPI:
    raw = os.getenv("PREDICTION_LOG", "monitoring/requests.jsonl")
    routes = RouteDistances.load(ROUTES_PATH) if ROUTES_PATH.exists() else None
    return create_app(
        routes=routes,
        log_path=Path(raw) if raw else None,
        drift_summary=Path(os.getenv("DRIFT_SUMMARY", "monitoring/drift_summary.json")),
        drift_report=Path(os.getenv("DRIFT_REPORT", "monitoring/drift_report.html")),
        drift_history=Path(os.getenv("DRIFT_HISTORY", "monitoring/drift_history.jsonl")),
    )
