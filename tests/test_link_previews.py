"""Shared links must show the hero/prediction card without waking the scale-to-zero app."""

import json
import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CADDY = (ROOT / "infra/gateway/Caddyfile").read_text()
PREVIEW = ROOT / "infra/gateway/preview"
SITE = ROOT / "services/web/site"
BASE = "https://homelab.tailc055f3.ts.net:10000"


def meta(html: str, prop: str) -> str:
    m = re.search(rf'<meta (?:property|name)="{re.escape(prop)}" content="([^"]*)"', html)
    assert m, f"missing {prop}"
    return m.group(1)


def test_gateway_answers_crawlers_from_static_files() -> None:
    crawler = CADDY.split("@crawler", 1)[1].split("@api", 1)[0]
    assert "root * /srv/preview" in crawler and "file_server" in crawler
    assert "sablier" not in crawler, "a crawler must never wake the stack"
    og = CADDY.split("handle /og/*", 1)[1].split("@crawler", 1)[0]
    assert "sablier" not in og and "file_server" in og
    # crawler and og blocks come before the Sablier-guarded ones, so they win
    assert CADDY.index("handle /og/*") < CADDY.index("@api path") < CADDY.rindex("sablier http")


def test_crawler_pattern_matches_the_big_platforms_and_not_browsers() -> None:
    pattern = re.search(r"header_regexp ua User-Agent (\(\?i\)\(.*\))", CADDY)
    assert pattern
    rx = re.compile(pattern.group(1))
    crawlers = [
        "Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)",
        "Twitterbot/1.0",
        "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)",
        "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
        "WhatsApp/2.23.20.0 A",
        "TelegramBot (like TwitterBot)",
        "LinkedInBot/1.0 (compatible; Mozilla/5.0)",
    ]
    browsers = [
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
        "curl/8.7.1",
    ]
    assert all(rx.search(ua) for ua in crawlers)
    assert not any(rx.search(ua) for ua in browsers)


def test_preview_pages_match_the_real_pages() -> None:
    for name in ("index.html", "engineering.html"):
        real, static = (SITE / name).read_text(), (PREVIEW / name).read_text()
        for prop in (
            "og:title",
            "og:description",
            "og:url",
            "og:image",
            "og:image:width",
            "og:image:height",
            "twitter:card",
        ):
            assert meta(real, prop) == meta(static, prop), (name, prop)


def test_card_urls_are_absolute_https_on_the_public_host() -> None:
    for name in ("index.html", "engineering.html"):
        html = (PREVIEW / name).read_text()
        for prop in ("og:url", "og:image", "twitter:image"):
            assert meta(html, prop).startswith(BASE + "/"), (name, prop)
    assert meta((PREVIEW / "index.html").read_text(), "og:url") == BASE + "/"


def test_og_images_exist_with_the_recommended_size() -> None:
    for name in ("home.png", "engineering.png"):
        path = PREVIEW / "og" / name
        assert path.exists() and path.stat().st_size < 300_000, name
        with Image.open(path) as img:
            assert img.size == (1200, 630) and img.format == "PNG"
    for name, image in (("index.html", "home.png"), ("engineering.html", "engineering.png")):
        assert meta((PREVIEW / name).read_text(), "og:image").endswith(f"/og/{image}")


def test_og_image_numbers_are_current() -> None:
    used = json.loads((PREVIEW / "og" / "meta.json").read_text())
    req = json.loads((SITE / "data/requirements.json").read_text())
    now = {
        "requirements": len(req["functional"]) + len(req["non_functional"]),
        "adrs": req["counts"]["adrs"],
        "tests": req["counts"]["tests"],
    }
    assert {k: used[k] for k in now} == now, "run: uv run python tools/make_og_images.py"


def test_gateway_image_ships_the_preview_files() -> None:
    dockerfile = (ROOT / "infra/gateway/Dockerfile").read_text()
    assert "COPY preview /srv/preview" in dockerfile
