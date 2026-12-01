"""Versioned request/response contract shared by the API, the UI and the monitoring job."""

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "2"  # 2: optional hour/weekday (pickup time, New York time); backwards compatible
ZoneId = Annotated[int, Field(ge=1, le=265, description="TLC taxi zone id")]
Hour = Annotated[int, Field(ge=0, le=23, description="Pickup hour 0-23, New York time")]
Weekday = Annotated[int, Field(ge=0, le=6, description="Pickup weekday, 0 = Monday ... 6 = Sunday")]
TimeSource = Literal["now", "given"]


def _both_or_neither(hour: int | None, weekday: int | None) -> None:
    if (hour is None) != (weekday is None):
        raise ValueError(
            "give both hour and weekday, or neither (then the current New York time is used)"
        )


class TripFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")

    PULocationID: ZoneId
    DOLocationID: ZoneId
    trip_distance: Annotated[
        float, Field(ge=0.1, le=100, description="Taximeter distance of the completed trip, miles")
    ]

    hour: Hour | None = None
    weekday: Weekday | None = None

    @field_validator("trip_distance")
    @classmethod
    def _finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("trip_distance must be finite")
        return value

    @model_validator(mode="after")
    def _time_is_complete(self) -> "TripFeatures":
        _both_or_neither(self.hour, self.weekday)
        return self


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
    hour: Hour | None = None
    weekday: Weekday | None = None

    @model_validator(mode="after")
    def _time_is_complete(self) -> "RouteRequest":
        _both_or_neither(self.hour, self.weekday)
        return self


class DistanceEstimate(BaseModel):
    distance_miles: float
    distance_source: DistanceSource
    route_trips: int = Field(description="Past trips behind an 'observed' distance, else 0")


class RoutePrediction(Prediction):
    distance_miles: float
    distance_source: DistanceSource
    route_trips: int
    hour: int = Field(description="Hour used for the estimate, New York time")
    weekday: int = Field(description="Weekday used, 0 = Monday")
    time_source: TimeSource = Field(description="'now' when the caller gave no time")
