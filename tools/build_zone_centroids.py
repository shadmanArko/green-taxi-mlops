"""Build src/greentaxi/zone_centroids.json from the TLC taxi_zones shapefile.

Source: https://d37ci6vzurychx.cloudfront.net/misc/taxi_zones.zip (NYC TLC, public).
The shapefile is in NAD83 / New York Long Island State Plane (feet), a projected system, so
plain Euclidean distance between centroids is accurate to well under 1% across NYC.
Output: {"<LocationID>": [x_miles, y_miles]}.
Usage: python tools/build_zone_centroids.py path/to/taxi_zones.shp (needs dev dependency `pyshp`)
"""

import itertools
import json
import sys
from pathlib import Path

import shapefile  # pyshp

OUT = Path(__file__).resolve().parents[1] / "src/greentaxi/zone_centroids.json"
FEET_PER_MILE = 5280.0


def centroid(points: list[tuple[float, float]], parts: list[int]) -> tuple[float, float, float]:
    """Signed-area centroid over all rings (holes have opposite orientation and subtract)."""
    area_sum = cx_sum = cy_sum = 0.0
    bounds = [*parts, len(points)]
    for start, end in itertools.pairwise(bounds):
        ring = points[start:end]
        for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], ring[0]], strict=True):
            cross = x0 * y1 - x1 * y0
            area_sum += cross
            cx_sum += (x0 + x1) * cross
            cy_sum += (y0 + y1) * cross
    area = area_sum / 2
    return cx_sum / (6 * area), cy_sum / (6 * area), abs(area)


def main(src: str) -> None:
    reader = shapefile.Reader(src)
    fields = [f[0] for f in reader.fields[1:]]
    out: dict[str, list[float]] = {}
    for rec, shp in zip(reader.records(), reader.shapes(), strict=True):
        zone_id = int(dict(zip(fields, rec, strict=True))["LocationID"])
        x, y, _ = centroid([tuple(p) for p in shp.points], list(shp.parts))
        out[str(zone_id)] = [round(x / FEET_PER_MILE, 4), round(y / FEET_PER_MILE, 4)]
    OUT.write_text(json.dumps(out, separators=(",", ":")) + "\n")
    print(f"wrote {len(out)} zone centroids to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
