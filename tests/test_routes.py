import math
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from greentaxi import api, routes
from tests.test_api import Fake


def trips(pu: str, do: str, miles: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"PULocationID": pu, "DOLocationID": do, "trip_distance": miles})


def table() -> routes.RouteDistances:
    # zone 161 -> 138 observed 9 times around 9 miles; same-zone 43 -> 43 observed ~0.8 mi
    df = pd.concat(
        [
            trips("161", "138", [8.5, 9, 9.2, 9.1, 8.9, 9.0, 9.3, 8.8, 9.1]),
            trips("43", "43", [0.7] * 6),
        ]
    )
    return routes.RouteDistances.build(df)


def test_centroids_cover_real_zones_and_distances_are_plausible() -> None:
    c = routes.centroids()
    assert len(c) == 263 and 264 not in c
    assert 5 < (routes.straight_miles(161, 138) or 0) < 7  # Midtown -> LaGuardia, as the crow flies
    assert routes.straight_miles(161, 264) is None


def test_observed_pair_uses_median_road_distance() -> None:
    d = table().estimate(161, 138)
    assert (d.source, d.trips) == ("observed", 9)
    assert d.miles == pytest.approx(9.0, abs=0.2)


def test_unobserved_pair_falls_back_to_scaled_straight_line() -> None:
    t = table()
    d = t.estimate(161, 132)  # no trips recorded
    assert d.source == "estimated" and d.trips == 0
    line = routes.straight_miles(161, 132)
    assert line and d.miles == pytest.approx(line * t.factor, rel=0.01)


def test_rare_pairs_are_not_trusted() -> None:
    t = routes.RouteDistances.build(trips("1", "2", [50.0, 51.0]))  # only 2 trips < MIN_TRIPS
    assert t.estimate(1, 2).source == "estimated"


def test_unknown_zone_and_same_zone_have_sane_fallbacks() -> None:
    t = table()
    assert t.estimate(161, 264).miles == t.fallback
    assert t.estimate(100, 100).miles == t.same_zone and t.estimate(100, 100).miles >= 0.3
    assert not math.isnan(t.factor)


def test_table_roundtrips_through_json(tmp_path: Path) -> None:
    p = tmp_path / "r.json"
    p.write_text(table().to_json())
    loaded = routes.RouteDistances.load(p)
    assert loaded.estimate(161, 138).miles == table().estimate(161, 138).miles


def client(tmp_path: Path) -> TestClient:
    loaded = api.LoadedModel(Fake(), "green-taxi-ride-duration", "3")
    app = api.create_app(lambda: loaded, tmp_path / "log.jsonl", routes=table())
    return TestClient(app)


def test_distance_endpoint(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        r = c.get("/distance", params={"pickup": 161, "dropoff": 138})
        assert r.status_code == 200
        assert r.json()["distance_source"] == "observed" and 8.5 < r.json()["distance_miles"] < 9.5
        assert c.get("/distance", params={"pickup": 0, "dropoff": 5}).status_code == 422
        assert c.get("/distance", params={"pickup": 5}).status_code == 422


def test_predict_route_uses_derived_distance_and_logs_it(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        r = c.post("/predict/route", json={"PULocationID": 161, "DOLocationID": 138})
    body = r.json()
    assert r.status_code == 200 and body["distance_source"] == "observed"
    assert body["duration_minutes"] == pytest.approx(10 + body["distance_miles"], abs=0.01)
    logged = (tmp_path / "log.jsonl").read_text()
    assert f'"trip_distance": {body["distance_miles"]}' in logged


def test_predict_route_accepts_manual_override(tmp_path: Path) -> None:
    with client(tmp_path) as c:
        body = c.post(
            "/predict/route", json={"PULocationID": 161, "DOLocationID": 138, "trip_distance": 12.5}
        ).json()
    assert (body["distance_source"], body["distance_miles"], body["duration_minutes"]) == (
        "override",
        12.5,
        22.5,
    )


def test_route_endpoints_503_without_a_table() -> None:
    loaded = api.LoadedModel(Fake(), "m", "1")
    with TestClient(api.create_app(lambda: loaded, None)) as c:
        assert c.get("/distance", params={"pickup": 1, "dropoff": 2}).status_code == 503
        assert (
            c.post("/predict/route", json={"PULocationID": 1, "DOLocationID": 2}).status_code == 503
        )
        # a manual distance needs no table
        assert (
            c.post(
                "/predict/route", json={"PULocationID": 1, "DOLocationID": 2, "trip_distance": 2}
            ).status_code
            == 200
        )
