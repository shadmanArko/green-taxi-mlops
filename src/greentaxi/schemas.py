"""Versioned request/response contract shared by the API, the UI and the monitoring job."""

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1"
ZoneId = Annotated[int, Field(ge=1, le=265, description="TLC taxi zone id")]


class TripFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")

    PULocationID: ZoneId
    DOLocationID: ZoneId
    trip_distance: Annotated[
        float, Field(ge=0.1, le=100, description="Taximeter distance of the completed trip, miles")
    ]

    @field_validator("trip_distance")
    @classmethod
    def _finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("trip_distance must be finite")
        return value


class Prediction(BaseModel):
    duration_minutes: float
    model_name: str
    model_version: str
    schema_version: str = SCHEMA_VERSION


class BatchRequest(BaseModel):
    trips: Annotated[list[TripFeatures], Field(min_length=1, max_length=1000)]


class BatchPrediction(BaseModel):
    predictions: list[float]
    model_name: str
    model_version: str
    schema_version: str = SCHEMA_VERSION


DistanceSource = Literal["observed", "estimated", "override"]


class RouteRequest(BaseModel):
    """Zones only: the API derives the typical road distance. `trip_distance` overrides it."""

    model_config = ConfigDict(extra="forbid")

    PULocationID: ZoneId
    DOLocationID: ZoneId
    trip_distance: Annotated[
        float | None,
        Field(default=None, ge=0.1, le=100, description="Optional known metered distance, miles"),
    ] = None


class DistanceEstimate(BaseModel):
    distance_miles: float
    distance_source: DistanceSource
    route_trips: int = Field(description="Past trips behind an 'observed' distance, else 0")


class RoutePrediction(Prediction):
    distance_miles: float
    distance_source: DistanceSource
    route_trips: int
