"""The local stack must use the right image for each job (a slim API image has no Evidently)."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
LOCAL = yaml.safe_load((ROOT / "infra/compose/compose.yaml").read_text())
SERVER = yaml.safe_load((ROOT / "infra/server/compose.yaml").read_text())


def test_local_drift_job_uses_the_monitor_image_and_api_the_slim_one() -> None:
    assert LOCAL["services"]["drift"]["build"]["target"] == "monitor"
    assert LOCAL["services"]["api"]["build"]["target"] == "api"
    assert LOCAL["services"]["drift"]["image"] != LOCAL["services"]["api"]["image"]


def test_server_stack_starts_asleep_friendly_services_only() -> None:
    labels = {n: s.get("labels", {}) for n, s in SERVER["services"].items()}
    assert set(labels) == {"api", "web"}
    assert all(v["sablier.group"] == "green-taxi-serving" for v in labels.values())
    assert all(s["restart"] == "no" for s in SERVER["services"].values())  # Sablier owns start/stop


def test_every_service_is_hardened() -> None:
    for compose in (LOCAL, SERVER):
        for name, svc in compose["services"].items():
            assert svc.get("read_only") is True, name
            assert svc.get("cap_drop") == ["ALL"], name
            assert "no-new-privileges:true" in svc.get("security_opt", []), name
