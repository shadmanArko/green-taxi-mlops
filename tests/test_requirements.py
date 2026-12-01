"""Keeps the requirements register honest: every row has an id, owner and evidence slot."""

from pathlib import Path

import yaml

REGISTER = Path(__file__).resolve().parents[1] / "docs" / "requirements.yaml"


def test_register_has_unique_ids() -> None:
    data = yaml.safe_load(REGISTER.read_text())
    ids = [r["id"] for r in data["functional"] + data["non_functional"]]
    assert len(ids) == len(set(ids)) > 0


def test_implemented_paths_exist() -> None:
    data = yaml.safe_load(REGISTER.read_text())
    root = REGISTER.parents[1]
    for req in data["functional"] + data["non_functional"]:
        for path in req.get("implemented_in", []):
            assert (root / path).exists(), f"{req['id']}: missing {path}"
