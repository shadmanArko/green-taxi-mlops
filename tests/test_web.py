"""Static checks for the front end: contract, safety and wiring, no browser required."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "services" / "web"
SITE = ROOT / "site"
HTML = (SITE / "index.html").read_text()
JS = re.sub(r"//[^\n]*", "", (SITE / "app.js").read_text())  # comments may mention banned APIs
NGINX = (ROOT / "nginx.conf").read_text()


def test_zones_cover_api_range_and_are_unique() -> None:
    zones = json.loads((SITE / "zones.json").read_text())
    ids = [z["id"] for z in zones]
    assert len(ids) == len(set(ids)) and 200 < len(ids) <= 265
    assert all(1 <= i <= 265 for i in ids)
    assert {"id", "zone", "borough"} == set(zones[0])
    assert all(z["borough"] not in {"Unknown", "N/A"} for z in zones)


def test_no_inline_script_style_or_handlers() -> None:
    """The CSP forbids inline code, so the markup must not rely on it."""
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", HTML)
    assert "<style" not in HTML
    assert not re.search(r"\son[a-z]+\s*=", HTML)
    assert " style=" not in HTML


def strip_comments(text: str) -> str:
    return re.sub(r"//[^\n]*", "", text)


def test_no_script_uses_innerhtml_or_eval() -> None:
    for script in SITE.glob("*.js"):
        code = strip_comments(script.read_text())
        assert "innerHTML" not in code, script.name
        assert "insertAdjacentHTML" not in code and "eval(" not in code, script.name


def test_referenced_assets_exist() -> None:
    for ref in re.findall(r'(?:src|href)="([^"#]+)"', HTML):
        if ref.startswith(("http", "api/")):
            continue
        assert (SITE / ref).exists(), ref


def test_ui_only_calls_allow_listed_api_routes() -> None:
    called = set(re.findall(r'"api/([a-z/]+)"', JS)) | set(
        re.findall(r'href="api/([a-z/]+)"', HTML)
    )
    allowed = set(re.findall(r"location = /api/([a-z/]+)", NGINX))
    assert called and called <= allowed


def test_metrics_and_admin_routes_are_not_exposed() -> None:
    assert "location = /api/metrics" not in NGINX
    assert "location /api/ { return 404; }" in NGINX
    assert "proxy_pass http://api:8000/metrics" not in NGINX


def test_predict_is_post_only_and_rate_limited() -> None:
    block = NGINX.split("location = /api/predict/route", 1)[1].split("proxy_pass", 1)[0]
    assert "405" in block and "limit_req zone=predict" in block


def test_report_has_its_own_sandboxing_csp_and_page_csp_is_strict() -> None:
    assert "sandbox allow-scripts" in NGINX
    assert "script-src 'self'" in NGINX and "'unsafe-inline'" in NGINX.split("drift/report", 1)[1]


def test_distance_is_derived_not_typed_by_default() -> None:
    assert 'id="dist-range"' not in HTML and "api/distance" in JS
    assert 'id="manual"' in HTML  # manual override stays available, off by default
    assert "checked" not in HTML.split('id="manual"', 1)[1].split(">", 1)[0]


def test_zone_picker_is_an_accessible_combobox_not_a_datalist() -> None:
    """A <datalist> filters by the text already in the box, hiding every other zone."""
    assert "<datalist" not in HTML and ' list="' not in HTML
    for fid in ("pu", "do"):
        assert f'id="{fid}" role="combobox"' in HTML
        assert (
            f'aria-controls="{fid}-list"' in HTML
            and f'id="{fid}-list" class="combo-list" role="listbox"' in HTML
        )
    # opening always lists every zone: focus/click/chevron call open("") with an empty filter
    assert 'input.addEventListener("focus", () => { open(""); input.select(); });' in JS
    assert 'input.addEventListener("input", () => { open(input.value); update(); });' in JS
    for key in ("ArrowDown", "Enter", "Escape"):
        assert f'"{key}"' in JS


def test_app_links_to_the_engineering_page() -> None:
    assert 'href="engineering.html"' in HTML
    assert (SITE / "engineering.html").exists()


def test_leave_control_sends_hour_and_weekday_only_when_chosen() -> None:
    assert 'data-when="now"' in HTML and 'data-when="later"' in HTML
    assert 'id="day"' in HTML and 'id="hour"' in HTML and 'id="time-used"' in HTML
    # "now" omits the fields (the API then uses the current New York time); "later" sends both
    assert "payload.hour = " in JS and "payload.weekday = " in JS and "if (laterOn())" in JS
    assert 'aria-checked="true" data-when="now"' in HTML  # the default is now
    assert "America/New_York" in JS


def test_rate_limits_are_keyed_per_visitor_not_per_socket_address() -> None:
    """Behind the gateway every request has the gateway's address; the key must be the visitor's."""
    zones = re.findall(r"limit_req_zone (\S+) zone=", NGINX)
    assert zones == ["$client_key", "$client_key"], zones
    assert "map $http_x_client_ip $client_key" in NGINX
    assert "default $binary_remote_addr;" in NGINX  # no header (local dev): fall back to the socket
    # only plausible address characters are accepted as a key (no header-injection tricks)
    assert '"~^[0-9A-Fa-f:.]{3,45}$" $http_x_client_ip;' in NGINX
