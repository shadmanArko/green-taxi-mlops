"""Single source of truth for feature names, cleaning rules and paths."""

from pathlib import Path

COLOR = "green"
TLC_URL = (
    "https://d37ci6vzurychx.cloudfront.net/trip-data/{color}_tripdata_{year}-{month:02d}.parquet"
)

PICKUP_TS = "lpep_pickup_datetime"
DROPOFF_TS = "lpep_dropoff_datetime"
CATEGORICAL = ["PULocationID", "DOLocationID"]
NUMERIC = ["trip_distance"]
# When the trip starts, New York time (TLC timestamps are local): hour 0-23, weekday 0=Monday.
TIME = ["hour", "weekday"]
FEATURES = [*CATEGORICAL, *NUMERIC, *TIME]
TARGET = "duration"

REQUIRED_RAW_COLUMNS = [PICKUP_TS, DROPOFF_TS, *CATEGORICAL, *NUMERIC]

# Cleaning rules (minutes / miles), from the supplied notebook.
MIN_DURATION, MAX_DURATION = 1.0, 60.0
MIN_DISTANCE, MAX_DISTANCE = 0.1, 100.0

TEST_FRACTION = 0.2
SEED = 42

EXPERIMENT = "green-taxi-monitoring"
REGISTERED_MODEL = "green-taxi-ride-duration"

DATA_DIR = Path("data/raw")
MODELS_DIR = Path("models")
REPORTS_DIR = Path("reports")


def raw_path(year: int, month: int, root: Path = DATA_DIR) -> Path:
    return root / f"{COLOR}_tripdata_{year}-{month:02d}.parquet"
