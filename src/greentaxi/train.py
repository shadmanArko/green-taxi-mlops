"""Train every candidate on a temporal split, log to MLflow, save the best model."""

import json
import os
from pathlib import Path

import click
import joblib
import mlflow
from dotenv import load_dotenv

from greentaxi import config, models, preprocess, routes
from greentaxi.ingest import load_raw, sha256_of
from greentaxi.metrics import evaluate

# Types our own models contain; skops refuses to load anything outside this allow-list.
TRUSTED_TYPES = [
    "collections.OrderedDict",
    "lightgbm.basic.Booster",
    "lightgbm.sklearn.LGBMRegressor",
]


def run(
    data_path: Path,
    year: int,
    month: int,
    models_dir: Path = config.MODELS_DIR,
    reports_dir: Path = config.REPORTS_DIR,
    model_names: list[str] | None = None,
) -> dict[str, dict[str, float]]:
    load_dotenv()
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment(config.EXPERIMENT)

    raw_train, raw_test = preprocess.temporal_split(preprocess.clean(load_raw(data_path)))
    # The model is trained and scored on what the API will feed it: route distances, not the
    # taximeter distance (see routes.serving_features and ADR-0008/0009).
    train_df, test_df, route_table = routes.serving_features(raw_train, raw_test)
    x_train, x_test = preprocess.to_records(train_df), preprocess.to_records(test_df)
    x_test_metered = preprocess.to_records(raw_test)
    data_hash = sha256_of(data_path)

    results: dict[str, dict[str, float]] = {}
    fitted = {}
    lineage: dict[str, dict[str, str]] = {}
    for name in model_names or models.MODEL_NAMES:
        pipeline = models.build(name)
        with mlflow.start_run(run_name=name):
            mlflow.set_tags(
                {
                    "model": name,
                    "dataset": f"{config.COLOR}-taxi",
                    "year": year,
                    "month": month,
                    "data_sha256": data_hash,
                    "split": "temporal",
                    "distance_input": "route_out_of_fold",
                    "features": ",".join(config.FEATURES),
                    "target": config.TARGET,
                }
            )
            mlflow.log_params(
                {"train_rows": len(train_df), "test_rows": len(test_df), "seed": config.SEED}
            )
            pipeline.fit(x_train, train_df[config.TARGET])
            metrics = evaluate(test_df[config.TARGET], pipeline.predict(x_test))
            metered = evaluate(raw_test[config.TARGET], pipeline.predict(x_test_metered))
            mlflow.log_metrics(metrics)
            mlflow.log_metrics({f"{k}_metered_input": v for k, v in metered.items()})
            info = mlflow.sklearn.log_model(
                pipeline,
                name="model",
                serialization_format="skops",
                skops_trusted_types=TRUSTED_TYPES,
            )
            active = mlflow.active_run()
            if active is None:
                raise RuntimeError("no active MLflow run")
            lineage[name] = {
                "run_id": active.info.run_id,
                "model_uri": info.model_uri,
                "model_id": info.model_id,
            }
        results[name] = metrics
        fitted[name] = pipeline

    best = min(results, key=lambda n: results[n]["rmse"])
    models_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(fitted[best], models_dir / "model.joblib")
    (models_dir / "route_distances.json").write_text(route_table.to_json())
    (models_dir / "model_metadata.json").write_text(
        json.dumps(
            {
                "model": best,
                "data_sha256": data_hash,
                "features": config.FEATURES,
                "year": year,
                "month": month,
                **lineage[best],
            },
            indent=2,
        )
        + "\n"
    )
    (reports_dir / "train_metrics.json").write_text(
        json.dumps({"best": best, "models": results}, indent=2) + "\n"
    )
    return results


@click.command()
@click.option("--year", type=int, default=2024, show_default=True)
@click.option("--month", type=click.IntRange(1, 12), default=1, show_default=True)
def main(year: int, month: int) -> None:
    results = run(config.raw_path(year, month), year, month)
    for name, m in results.items():
        click.echo(f"{name:20s} rmse={m['rmse']:.3f} mae={m['mae']:.3f} r2={m['r2']:.3f}")


if __name__ == "__main__":
    main()
