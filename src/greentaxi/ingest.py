"""Download a TLC Green Taxi month, verify it against the raw contract, write a manifest."""

import hashlib
import json
import urllib.request
from pathlib import Path

import click
import pandas as pd

from greentaxi import config


class ContractError(ValueError):
    """The raw file does not satisfy the raw-data contract."""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path) -> int:
    """Check required columns and types; return the row count."""
    import pyarrow.parquet as pq

    meta = pq.ParquetFile(path)
    schema = meta.schema_arrow
    missing = [c for c in config.REQUIRED_RAW_COLUMNS if c not in schema.names]
    if missing:
        raise ContractError(f"missing columns: {missing}")
    for col in (config.PICKUP_TS, config.DROPOFF_TS):
        if not str(schema.field(col).type).startswith("timestamp"):
            raise ContractError(f"{col} must be a timestamp, got {schema.field(col).type}")
    for col in config.CATEGORICAL:
        if "int" not in str(schema.field(col).type):
            raise ContractError(f"{col} must be an integer zone id")
    return int(meta.metadata.num_rows)


def write_manifest(path: Path, year: int, month: int, rows: int) -> Path:
    manifest = path.with_suffix(".manifest.json")
    manifest.write_text(
        json.dumps(
            {
                "file": path.name,
                "year": year,
                "month": month,
                "rows": rows,
                "sha256": sha256_of(path),
            },
            indent=2,
        )
        + "\n"
    )
    return manifest


def ingest(year: int, month: int, root: Path = config.DATA_DIR, url: str | None = None) -> Path:
    """Idempotent: an existing, valid file is kept; an invalid download never stays on disk."""
    root.mkdir(parents=True, exist_ok=True)
    target = config.raw_path(year, month, root)
    if not target.exists():
        source = url or config.TLC_URL.format(color=config.COLOR, year=year, month=month)
        if not source.startswith(("https://", "file://")):
            raise ValueError("only https:// or file:// sources are allowed")
        tmp = target.with_suffix(".part")
        urllib.request.urlretrieve(source, tmp)  # noqa: S310 - scheme checked above
        try:
            verify(tmp)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        tmp.replace(target)
    rows = verify(target)
    write_manifest(target, year, month, rows)
    return target


def load_raw(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path, columns=config.REQUIRED_RAW_COLUMNS)


@click.command()
@click.option("--year", type=int, default=2024, show_default=True)
@click.option("--month", type=click.IntRange(1, 12), default=1, show_default=True)
def main(year: int, month: int) -> None:
    path = ingest(year, month)
    click.echo(f"ingested {path}")


if __name__ == "__main__":
    main()
