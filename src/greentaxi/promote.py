"""Gated promotion: a challenger becomes @champion only if it is genuinely better.

The champion and the challenger are both re-scored on the *same* test split, so the
comparison is fair even when the champion was trained on different data.
"""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

import click
import mlflow
import pandas as pd
from dotenv import load_dotenv
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from mlflow.sklearn import load_model as _mlflow_load_model
from sklearn.pipeline import Pipeline

from greentaxi import config, preprocess, routes
from greentaxi.ingest import load_raw
from greentaxi.metrics import evaluate

CHAMPION = "champion"
PREVIOUS = "previous"
MIN_IMPROVEMENT = 0.005  # challenger RMSE must be >= 0.5% lower
MAX_SLICE_REGRESSION = 0.05  # and no slice may get > 5% worse
SLICES: dict[str, tuple[float, float]] = {
    "short_lt_1mi": (0.0, 1.0),
    "medium_1_3mi": (1.0, 3.0),
    "long_ge_3mi": (3.0, float("inf")),
}


@dataclass(frozen=True)
class Decision:
    promote: bool
    reason: str
    champion_rmse: float | None = None
    challenger_rmse: float | None = None


def load_model(uri: str) -> Pipeline:
    model: Pipeline = _mlflow_load_model(uri)  # type: ignore[no-untyped-call]
    return model


def slice_rmse(model: Pipeline, test_df: pd.DataFrame) -> dict[str, float]:
    out: dict[str, float] = {}
    for name, (low, high) in SLICES.items():
        part = test_df[(test_df["trip_distance"] >= low) & (test_df["trip_distance"] < high)]
        if len(part):
            out[name] = evaluate(part[config.TARGET], model.predict(preprocess.to_records(part)))[
                "rmse"
            ]
    return out


def decide(
    champion: dict[str, float],
    challenger: dict[str, float],
    champion_slices: dict[str, float],
    challenger_slices: dict[str, float],
) -> Decision:
    c_rmse, n_rmse = champion["rmse"], challenger["rmse"]
    gain = (c_rmse - n_rmse) / c_rmse
    if gain < MIN_IMPROVEMENT:
        return Decision(
            False, f"overall RMSE gain {gain:.2%} < required {MIN_IMPROVEMENT:.1%}", c_rmse, n_rmse
        )
    for name, old in champion_slices.items():
        new = challenger_slices.get(name)
        if new is not None and (new - old) / old > MAX_SLICE_REGRESSION:
            return Decision(
                False,
                f"slice {name} regresses {(new - old) / old:.1%} > {MAX_SLICE_REGRESSION:.0%}",
                c_rmse,
                n_rmse,
            )
    return Decision(True, f"RMSE improved {gain:.2%}, no slice regressed", c_rmse, n_rmse)


def _connect() -> MlflowClient:
    load_dotenv()
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    return MlflowClient()


def _alias_version(client: MlflowClient, alias: str) -> str | None:
    try:
        return str(client.get_model_version_by_alias(config.REGISTERED_MODEL, alias).version)
    except MlflowException:
        return None


def _ensure_registered(client: MlflowClient) -> None:
    try:
        client.create_registered_model(
            config.REGISTERED_MODEL,
            tags={"framework": "scikit-learn"},
            description="Estimates NYC Green Taxi trip duration in minutes (historical replay).",
        )
    except MlflowException as exc:
        if exc.error_code != "RESOURCE_ALREADY_EXISTS":
            raise


def promote(data_path: Path, metadata_path: Path, client: MlflowClient | None = None) -> Decision:
    client = client or _connect()
    meta = json.loads(metadata_path.read_text())
    _ensure_registered(client)

    version = client.create_model_version(
        name=config.REGISTERED_MODEL,
        source=meta["model_uri"],
        model_id=meta["model_id"],
        run_id=meta["run_id"],
        tags={"model": meta["model"], "data_sha256": meta["data_sha256"]},
    )

    raw_train, raw_test = preprocess.temporal_split(preprocess.clean(load_raw(data_path)))
    # Compare both models on what the API feeds them (route distances).
    _, test_df, _ = routes.serving_features(raw_train, raw_test)
    challenger = load_model(meta["model_uri"])
    challenger_metrics = evaluate(
        test_df[config.TARGET], challenger.predict(preprocess.to_records(test_df))
    )

    current = _alias_version(client, CHAMPION)
    if current is None:
        decision = Decision(True, "no champion yet", None, challenger_metrics["rmse"])
    else:
        champion = load_model(f"models:/{config.REGISTERED_MODEL}@{CHAMPION}")
        champion_metrics = evaluate(
            test_df[config.TARGET], champion.predict(preprocess.to_records(test_df))
        )
        decision = decide(
            champion_metrics,
            challenger_metrics,
            slice_rmse(champion, test_df),
            slice_rmse(challenger, test_df),
        )

    client.set_model_version_tag(
        config.REGISTERED_MODEL,
        version.version,
        "promotion",
        json.dumps(asdict(decision)),
    )
    if decision.promote:
        if current is not None:
            client.set_registered_model_alias(config.REGISTERED_MODEL, PREVIOUS, current)
        client.set_registered_model_alias(config.REGISTERED_MODEL, CHAMPION, version.version)
    return decision


def rollback(client: MlflowClient | None = None) -> str:
    """Point @champion back at @previous; returns the version now serving."""
    client = client or _connect()
    previous = _alias_version(client, PREVIOUS)
    if previous is None:
        raise click.ClickException("no previous version to roll back to")
    client.set_registered_model_alias(config.REGISTERED_MODEL, CHAMPION, previous)
    return previous


@click.group()
def cli() -> None:
    """Promotion gate and rollback for the green-taxi registry."""


@cli.command("promote")
@click.option("--year", type=int, default=2024, show_default=True)
@click.option("--month", type=click.IntRange(1, 12), default=1, show_default=True)
def promote_cmd(year: int, month: int) -> None:
    decision = promote(config.raw_path(year, month), config.MODELS_DIR / "model_metadata.json")
    click.echo(("PROMOTED: " if decision.promote else "KEPT CHAMPION: ") + decision.reason)


@cli.command("rollback")
def rollback_cmd() -> None:
    click.echo(f"champion is now version {rollback()}")


if __name__ == "__main__":
    cli()
