"""Data and prediction drift: Evidently report + a small JSON summary Prometheus can scrape.

Reference = the January training data scored by the model. Current = what the API actually served
(`monitoring/requests.jsonl`). PSI (numeric) and Jensen-Shannon (zone ids) are used instead of
p-value tests, which flag *everything* on large samples.
"""

import json
import os
import warnings
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import click
import joblib
import pandas as pd

from greentaxi import config, preprocess, routes
from greentaxi.ingest import load_raw

with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset

REFERENCE_PATH = Path(os.getenv("REFERENCE_PATH", "monitoring/reference.parquet"))
REQUEST_LOG = Path(os.getenv("PREDICTION_LOG", "monitoring/requests.jsonl"))
SUMMARY_PATH = Path(os.getenv("DRIFT_SUMMARY", "monitoring/drift_summary.json"))
REPORT_PATH = Path(os.getenv("DRIFT_REPORT", "monitoring/drift_report.html"))
# One line per completed run, so the Model-health page can show drift over time (the summary above
# only ever holds the latest run).
HISTORY_PATH = Path(os.getenv("DRIFT_HISTORY", str(SUMMARY_PATH.with_name("drift_history.jsonl"))))
HISTORY_KEEP = 1_000

PREDICTION = "prediction"
# "When" columns are scored and shown but do not count towards dataset drift: visitors choose the
# hour themselves, so a different mix of hours is a different audience, not a new environment.
INFORMATIONAL = frozenset(config.TIME)
MIN_ROWS = 500
TOP_ZONES = 25  # rarer zones are pooled as 'other': 260 sparse categories make JS noisy
PSI_THRESHOLD = 0.2
JS_THRESHOLD = 0.15
DRIFT_SHARE = 0.5
REFERENCE_ROWS = 20_000


@dataclass
class DriftSummary:
    status: str  # "ok" | "insufficient_data"
    generated_at: str
    reference_rows: int
    current_rows: int
    drift_detected: bool = False
    drift_share: float = 0.0
    columns: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2) + "\n"


def build_reference(model_path: Path, data_path: Path, out: Path = REFERENCE_PATH) -> int:
    """Score the training split with the packaged model and store features + prediction."""
    model = joblib.load(model_path)
    raw_train, raw_test = preprocess.temporal_split(preprocess.clean(load_raw(data_path)))
    # Reference inputs are what the API sees: route distances (out-of-fold for training rows).
    train_df, _, _ = routes.serving_features(raw_train, raw_test)
    sample = train_df.sample(min(REFERENCE_ROWS, len(train_df)), random_state=config.SEED)
    frame = sample[config.FEATURES].copy()
    frame[PREDICTION] = model.predict(preprocess.to_records(sample))
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out)
    return len(frame)


def _typed(df: pd.DataFrame) -> pd.DataFrame:
    out = df[[*config.FEATURES, PREDICTION]].copy()
    out[config.CATEGORICAL] = out[config.CATEGORICAL].astype(str)
    numeric = [*config.NUMERIC, *config.TIME, PREDICTION]
    out[numeric] = out[numeric].astype(float)
    return out


def _pool_zones(ref: pd.DataFrame, cur: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    ref, cur = ref.copy(), cur.copy()
    for col in config.CATEGORICAL:
        keep = set(ref[col].value_counts().head(TOP_ZONES).index)
        ref[col] = ref[col].where(ref[col].isin(keep), "other")
        cur[col] = cur[col].where(cur[col].isin(keep), "other")
    return ref, cur


def load_current(log: Path, last_n: int | None = None) -> pd.DataFrame:
    if (
        not log.exists() or not log.read_text().strip()
    ):  # absent or just reset: nothing to judge yet
        return pd.DataFrame(columns=[*config.FEATURES, PREDICTION])
    df = pd.read_json(log, lines=True)
    if last_n:
        df = df.tail(last_n)
    if "ts" in df:  # rows logged before pickup time existed: derive it from the request timestamp
        local = pd.to_datetime(df["ts"], utc=True).dt.tz_convert("America/New_York")
        for col, derived in (("hour", local.dt.hour), ("weekday", local.dt.dayofweek)):
            df[col] = df[col].fillna(derived) if col in df else derived
    return _typed(df)


def analyse(
    reference: pd.DataFrame, current: pd.DataFrame, html_out: Path | None = REPORT_PATH
) -> DriftSummary:
    ref, cur = _typed(reference), _typed(current) if len(current) else current
    now = datetime.now(UTC).isoformat()
    if len(cur) < MIN_ROWS:
        return DriftSummary("insufficient_data", now, len(ref), len(cur))
    ref, cur = _pool_zones(ref, cur)

    definition = DataDefinition(
        numerical_columns=[*config.NUMERIC, *config.TIME, PREDICTION],
        categorical_columns=config.CATEGORICAL,
    )
    report = Report(
        [
            DataDriftPreset(
                num_method="psi",
                num_threshold=PSI_THRESHOLD,
                cat_method="jensenshannon",
                cat_threshold=JS_THRESHOLD,
                drift_share=DRIFT_SHARE,
            )
        ]
    )
    snapshot = report.run(
        Dataset.from_pandas(cur, data_definition=definition),
        Dataset.from_pandas(ref, data_definition=definition),
    )
    columns: dict[str, dict[str, Any]] = {}
    for metric in snapshot.dict()["metrics"]:
        cfg = metric["config"]
        if cfg.get("type", "").endswith("ValueDrift"):
            score = float(metric["value"])
            columns[cfg["column"]] = {
                "score": score,
                "method": cfg["method"],
                "threshold": cfg["threshold"],
                "drifted": score >= cfg["threshold"],
                "counts": cfg["column"] not in INFORMATIONAL,
            }
    counting = [c for c in columns.values() if c["counts"]]
    share = sum(c["drifted"] for c in counting) / len(counting)
    if html_out:
        html_out.parent.mkdir(parents=True, exist_ok=True)
        snapshot.save_html(str(html_out))
    return DriftSummary("ok", now, len(ref), len(cur), share >= DRIFT_SHARE, share, columns)


def append_history(
    summary: DriftSummary, path: Path = HISTORY_PATH, keep: int = HISTORY_KEEP
) -> bool:
    """Record a completed run (one compact JSON line). Runs without enough data are skipped."""
    if summary.status != "ok":
        return False
    record = {
        "generated_at": summary.generated_at,
        "current_rows": summary.current_rows,
        "drift_detected": summary.drift_detected,
        "drift_share": round(summary.drift_share, 4),
        "scores": {name: round(c["score"], 4) for name, c in summary.columns.items()},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(record) + "\n")
    trim_log(path, keep)
    return True


def trim_log(log: Path, keep: int) -> int:
    """Keep only the newest `keep` lines so the request log cannot grow without bound.

    Replaced atomically; the API opens the file per write, so it never holds a stale handle.
    Returns the number of lines dropped.
    """
    if not log.exists():
        return 0
    lines = log.read_text().splitlines()
    if len(lines) <= keep:
        return 0
    tmp = log.with_suffix(".trim")
    tmp.write_text("\n".join(lines[-keep:]) + "\n")
    tmp.replace(log)
    return len(lines) - keep


@click.group()
def cli() -> None:
    """Drift monitoring."""


@cli.command("reference")
@click.option("--year", type=int, default=2024)
@click.option("--month", type=click.IntRange(1, 12), default=1)
def reference_cmd(year: int, month: int) -> None:
    n = build_reference(config.MODELS_DIR / "model.joblib", config.raw_path(year, month))
    click.echo(f"reference: {n} rows -> {REFERENCE_PATH}")


@cli.command("run")
@click.option("--current", type=click.Path(path_type=Path), default=REQUEST_LOG, show_default=True)
@click.option("--last-n", type=int, default=None, help="only the most recent N requests")
@click.option("--trim-to", type=int, default=20_000, show_default=True, help="cap the request log")
def run_cmd(current: Path, last_n: int | None, trim_to: int) -> None:
    summary = analyse(pd.read_parquet(REFERENCE_PATH), load_current(current, last_n))
    SUMMARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_PATH.write_text(summary.to_json())
    append_history(summary)
    dropped = trim_log(current, trim_to)
    if dropped:
        click.echo(f"trimmed {dropped} old requests from {current}")
    click.echo(
        f"{summary.status}: rows={summary.current_rows} drift_share={summary.drift_share:.2f} "
        f"detected={summary.drift_detected}"
    )


if __name__ == "__main__":
    cli()
