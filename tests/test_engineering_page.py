"""The engineering showcase must stay true: real files, ids, tests and numbers."""

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "services/web/site"
ENG = json.loads((SITE / "data/engineering.json").read_text())
REQ = json.loads((SITE / "data/requirements.json").read_text())
SECTIONS = ENG["departments"] + ENG["components"]

# Node box size used by the diagram (engineering.js: W, H)
NODE_W, NODE_H = 164, 88


def _load_builder() -> Any:
    spec = importlib.util.spec_from_file_location(
        "build_site_data", ROOT / "tools/build_site_data.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_code_path_in_the_showcase_exists() -> None:
    missing = [(s["id"], p) for s in SECTIONS for p in s["code"] if not (ROOT / p).exists()]
    assert not missing, missing


def test_requirement_ids_in_the_showcase_are_real() -> None:
    ids = {r["id"] for r in REQ["functional"] + REQ["non_functional"]}
    bad = [(s["id"], r) for s in SECTIONS for r in s["reqs"] if r not in ids]
    assert not bad, bad


def test_adr_numbers_in_the_showcase_are_real() -> None:
    numbers = {a["n"] for a in REQ["adrs"]}
    bad = [(s["id"], n) for s in SECTIONS for n in s["adrs"] if n not in numbers]
    assert not bad, bad


def test_named_tests_exist() -> None:
    source = "\n".join(p.read_text() for p in (ROOT / "tests").glob("test_*.py"))
    names = [t for c in ENG["components"] for t in c["tests"] if re.fullmatch(r"test_\w+", t)]
    assert names
    missing = [n for n in names if f"def {n}(" not in source]
    assert not missing, missing


def test_requirements_json_is_in_sync_with_the_register() -> None:
    fresh = json.loads(json.dumps(_load_builder().build(), ensure_ascii=False))
    assert fresh == REQ, "run: uv run python tools/build_site_data.py"


def test_every_requirement_is_covered_by_a_department_or_component() -> None:
    covered = {r for s in SECTIONS for r in s["reqs"]}
    ids = {r["id"] for r in REQ["functional"] + REQ["non_functional"]}
    assert ids - covered == set(), f"not shown anywhere on the page: {sorted(ids - covered)}"


def test_diagram_is_a_valid_graph_without_overlapping_nodes() -> None:
    comps = {c["id"]: c for c in ENG["components"]}
    assert all(a in comps and b in comps for a, b, _ in ENG["edges"])
    boxes = [(c["x"], c["y"]) for c in comps.values()]
    for i, (x1, y1) in enumerate(boxes):
        assert x1 >= 0 and x1 + NODE_W <= 960 and y1 >= 0 and y1 + NODE_H <= 570
        for x2, y2 in boxes[i + 1 :]:
            assert abs(x1 - x2) >= NODE_W or abs(y1 - y2) >= NODE_H, "nodes overlap"


def test_results_match_the_reports() -> None:
    train = json.loads((ROOT / "reports/train_metrics.json").read_text())["models"]
    stats = json.loads((ROOT / "reports/model_card_stats.json").read_text())
    route = json.loads((ROOT / "reports/route_eval.json").read_text())
    shown = {m["name"]: m for m in ENG["results"]["models"]}
    assert shown["Mean baseline"]["rmse"] == round(train["mean_baseline"]["rmse"], 2)
    assert shown["Linear regression"]["rmse"] == round(train["linear_regression"]["rmse"], 2)
    assert shown["LightGBM (served)"]["rmse"] == round(train["lightgbm"]["rmse"], 2)
    assert ENG["results"]["with_true_distance"]["rmse"] == round(
        route["true_metered_distance"]["rmse"], 2
    )
    by_source = {x["name"]: x for x in ENG["results"]["by_source"]}
    assert by_source["Route with history"]["rmse"] == round(
        stats["by_distance_source"]["observed"]["rmse"], 2
    )
    assert by_source["Map estimate"]["rmse"] == round(
        stats["by_distance_source"]["estimated"]["rmse"], 2
    )
    bands = {x["name"].split(" ")[0]: x["rmse"] for x in ENG["results"]["by_band"]}
    assert bands["Long"] == round(stats["by_distance_band"]["long (>=3 mi)"]["rmse"], 2)
    latency = json.loads((ROOT / "reports/latency_homelab.json").read_text())
    assert ENG["results"]["operations"]["p95_ms"] == latency["p95_ms"]


def test_page_links_to_github_and_has_no_inline_code() -> None:
    html = (SITE / "engineering.html").read_text()
    assert ENG["repo"] == "https://github.com/shadmanArko/green-taxi-mlops"
    assert ENG["repo"] in html
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html) and "<style" not in html
    assert not re.search(r"\son[a-z]+\s*=", html) and " style=" not in html
