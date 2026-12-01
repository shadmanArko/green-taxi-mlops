"""Build services/web/site/zones.json from the TLC taxi zone lookup CSV.

Source: https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv (NYC TLC, public).
Usage: python tools/build_zones.py path/to/taxi_zone_lookup.csv
"""

import csv
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "services/web/site/zones.json"


def main(src: str) -> None:
    zones = []
    with open(src, newline="") as fh:
        for row in csv.DictReader(fh):
            borough, zone = row["Borough"].strip(), row["Zone"].strip()
            if borough in {"Unknown", "N/A"} or zone in {"NV", "NA", "Outside of NYC"}:
                continue  # not a real, selectable place
            zones.append({"id": int(row["LocationID"]), "zone": zone, "borough": borough})
    zones.sort(key=lambda z: (z["borough"], z["zone"]))
    OUT.write_text(json.dumps(zones, separators=(",", ":")) + "\n")
    print(f"wrote {len(zones)} zones to {OUT}")


if __name__ == "__main__":
    main(sys.argv[1])
