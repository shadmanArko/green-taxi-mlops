"""Generate services/web/site/data/requirements.json for the Engineering page.

Single source of truth stays docs/requirements.yaml (plus the repo itself for the counts), so the
public showcase can never drift from the register. Run after editing the register; a test checks the
committed file is current.   Usage: uv run python tools/build_site_data.py
"""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "services/web/site/data/requirements.json"


def build() -> dict[str, object]:
    reg = yaml.safe_load((ROOT / "docs/requirements.yaml").read_text())

    def rows(kind: str) -> list[dict[str, object]]:
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "owner": r["owner"],
                "status": r["status"],
                "implemented_in": r.get("implemented_in", []),
                "evidence": r.get("evidence", []),
            }
            for r in reg[kind]
        ]

    adrs = []
    for f in sorted((ROOT / "docs/adr").glob("0*.md")):
        title = f.read_text().splitlines()[0].removeprefix("# ")
        adrs.append(
            {"n": int(f.name[:4]), "title": title.split(": ", 1)[-1], "file": f"docs/adr/{f.name}"}
        )
    tests = sum(
        len(re.findall(r"^def test_", p.read_text(), flags=re.M))
        for p in (ROOT / "tests").glob("test_*.py")
    )
    return {
        "product": reg["product"],
        "goal": " ".join(str(reg["goal"]).split()),
        "functional": rows("functional"),
        "non_functional": rows("non_functional"),
        "adrs": adrs,
        "counts": {
            "adrs": len(adrs),
            "tests": tests,
            "workflows": len(list((ROOT / ".github/workflows").glob("*.yml"))),
        },
    }


def main() -> None:
    OUT.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
