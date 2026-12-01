"""Draw the 1200x630 link-preview cards (Open Graph) into infra/gateway/preview/og/.

Pure Pillow, no network: the cards mirror the app's hero/prediction page and the engineering page.
Re-run after changing the numbers or look:  uv run python tools/make_og_images.py
"""

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "infra/gateway/preview/og"
DATA = ROOT / "services/web/site/data/requirements.json"
S = 2  # draw at 2x, then downsample for smooth edges
W, H = 1200 * S, 630 * S

BG1, BG2 = (14, 21, 18), (18, 38, 29)
SURFACE, LINE = (21, 31, 26), (46, 64, 54)
INK, MUTED = (232, 240, 236), (147, 167, 156)
GREEN, GREEN_SOFT = (52, 199, 123), (20, 48, 31)
BLUE, BLUE_SOFT = (106, 168, 255), (20, 37, 61)
URL = "homelab.tailc055f3.ts.net:10000"

FONT_REG = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
FONT_BOLD = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def font(paths: list[str], size: int) -> ImageFont.FreeTypeFont:
    for p in paths:
        if Path(p).exists():
            return ImageFont.truetype(p, size * S)
    raise SystemExit("no usable TrueType font found; edit FONT_REG/FONT_BOLD")


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG1)
    px = img.load()
    if px is None:
        raise RuntimeError("cannot access pixels")
    for y in range(H):  # vertical gradient
        t = y / H
        row = tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3))
        for x in range(W):
            px[x, y] = row
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([W - 520 * S, -260 * S, W + 260 * S, 420 * S], fill=(52, 199, 123, 38))
    d.ellipse([-300 * S, H - 220 * S, 380 * S, H + 300 * S], fill=(106, 168, 255, 22))
    return img, d


def rrect(
    d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], r: int, fill=None, outline=None, width=2
) -> None:
    x0, y0, x1, y1 = (v * S for v in box)
    d.rounded_rectangle([x0, y0, x1, y1], r * S, fill=fill, outline=outline, width=width * S)


def text(
    d: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    s: str,
    f: ImageFont.FreeTypeFont,
    fill,
    anchor="la",
) -> None:
    d.text((xy[0] * S, xy[1] * S), s, font=f, fill=fill, anchor=anchor)


def brand(d: ImageDraw.ImageDraw) -> None:
    rrect(d, (64, 52, 112, 100), 12, fill=GREEN)
    d.polygon(
        [(76 * S, 84 * S), (80 * S, 68 * S), (96 * S, 68 * S), (100 * S, 84 * S)], fill=(6, 36, 20)
    )
    reg, bold = font(FONT_REG, 32), font(FONT_BOLD, 32)
    text(d, (128, 62), "Green Taxi", reg, INK)
    text(d, (128 + int(d.textlength("Green Taxi ", font=reg) / S), 62), "Trip Time", bold, INK)


def footer(d: ImageDraw.ImageDraw, label: str) -> None:
    text(d, (64, 568), label, font(FONT_REG, 26), MUTED)
    text(d, (1136, 568), URL, font(FONT_BOLD, 26), GREEN, anchor="ra")


def chip(d: ImageDraw.ImageDraw, x: int, y: int, label: str, fill, ink) -> int:
    f = font(FONT_BOLD, 24)
    w = int(d.textlength(label, font=f) / S) + 36
    rrect(d, (x, y, x + w, y + 46), 23, fill=fill, outline=LINE, width=1)
    text(d, (x + 18, y + 11), label, f, ink)
    return x + w + 12


def example() -> dict[str, object]:
    """The card's example, computed by the packaged model so the picture can never lie."""
    import joblib

    from greentaxi import config, routes

    dist = routes.RouteDistances.load(ROOT / "models/route_distances.json").estimate(74, 138)
    model = joblib.load(ROOT / config.MODELS_DIR / "model.joblib")
    row = [
        {
            "PULocationID": "74",
            "DOLocationID": "138",
            "trip_distance": dist.miles,
            "hour": 17,
            "weekday": 4,
        }
    ]
    return {
        "miles": dist.miles,
        "trips": dist.trips,
        "minutes": round(float(model.predict(row)[0])),
    }


def home(ex: dict[str, object]) -> Image.Image:
    img, d = canvas()
    brand(d)
    f = font(FONT_BOLD, 76)
    for i, line in enumerate(["How long", "does the", "ride take?"]):
        text(d, (64, 150 + i * 92), line, f, INK)
    for i, line in enumerate(
        [
            "Pick two NYC zones and a time.",
            "Get a duration estimate; the",
            "distance is worked out for you.",
        ]
    ):
        text(d, (64, 436 + i * 40), line, font(FONT_REG, 30), MUTED)
    footer(d, "Live demo")
    # mock prediction card
    rrect(d, (700, 90, 1136, 540), 28, fill=SURFACE, outline=LINE, width=2)
    lab, val = font(FONT_BOLD, 19), font(FONT_REG, 26)
    field = (14, 21, 18)
    text(d, (736, 110), "PICKUP ZONE", lab, MUTED)
    rrect(d, (736, 136, 1100, 180), 12, fill=field, outline=LINE, width=2)
    text(d, (752, 144), "East Harlem North", val, INK)
    text(d, (736, 194), "DROPOFF ZONE", lab, MUTED)
    rrect(d, (736, 220, 1100, 264), 12, fill=field, outline=LINE, width=2)
    text(d, (752, 228), "LaGuardia Airport", val, INK)
    text(d, (736, 278), "WHEN, NEW YORK TIME", lab, MUTED)
    rrect(d, (736, 304, 1100, 348), 12, fill=field, outline=LINE, width=2)
    text(d, (752, 312), "Friday 17:00", val, INK)
    rrect(d, (736, 364, 1100, 408), 12, fill=GREEN_SOFT, outline=LINE, width=1)
    text(d, (752, 371), f"{ex['miles']} mi", font(FONT_BOLD, 26), GREEN)
    text(d, (846, 376), f"from {ex['trips']} past trips", font(FONT_REG, 20), MUTED)
    text(d, (736, 424), "ESTIMATED DURATION", lab, MUTED)
    text(d, (736, 446), str(ex["minutes"]), font(FONT_BOLD, 76), GREEN)
    minutes_w = int(d.textlength(str(ex["minutes"]), font=font(FONT_BOLD, 76)) / S)
    text(d, (736 + minutes_w + 14, 494), "min", font(FONT_BOLD, 30), MUTED)
    return img.resize((W // S, H // S), Image.LANCZOS)


def counts() -> dict[str, int]:
    req = json.loads(DATA.read_text())
    return {
        "requirements": len(req["functional"]) + len(req["non_functional"]),
        "adrs": req["counts"]["adrs"],
        "tests": req["counts"]["tests"],
    }


def engineering(n: dict[str, int]) -> Image.Image:
    img, d = canvas()
    brand(d)
    text(d, (64, 124), "How it was built", font(FONT_BOLD, 80), INK)
    text(
        d,
        (64, 222),
        "Requirements, departments and a clickable high-level to",
        font(FONT_REG, 30),
        MUTED,
    )
    text(d, (64, 262), "low-level design of an end-to-end MLOps system.", font(FONT_REG, 30), MUTED)
    text(
        d,
        (64, 308),
        "  \u00b7  ".join(
            [
                f"{n['requirements']} requirements",
                f"{n['adrs']} decisions",
                f"{n['tests']} tests",
                "4 signed images",
            ]
        ),
        font(FONT_BOLD, 28),
        GREEN,
    )

    def box(x: int, y: int, label: str, sub: str, color) -> None:
        rrect(d, (x, y, x + 196, y + 84), 16, fill=SURFACE, outline=color, width=3)
        text(d, (x + 16, y + 12), label, font(FONT_BOLD, 26), INK)
        text(d, (x + 16, y + 50), sub, font(FONT_REG, 19), MUTED)

    def arrow(x0: int, x1: int, y: int) -> None:
        d.line([(x0 * S, y * S), (x1 * S, y * S)], fill=MUTED, width=3 * S)
        d.polygon(
            [(x1 * S, y * S), ((x1 - 12) * S, (y - 7) * S), ((x1 - 12) * S, (y + 7) * S)],
            fill=MUTED,
        )

    rows = [
        (
            "BUILD TIME",
            340,
            GREEN,
            [
                ("Data", "TLC trips"),
                ("Train", "3 models"),
                ("Registry", "gated"),
                ("CI/CD", "signed images"),
            ],
        ),
        (
            "RUN TIME",
            456,
            BLUE,
            [("Gateway", "scale-to-zero"), ("Web + API", "validated"), ("Drift", "Evidently")],
        ),
    ]
    for label, y, color, items in rows:
        text(d, (64, y - 4), label, font(FONT_BOLD, 17), color)
        for i, (a, b) in enumerate(items):
            x = 64 + i * 262
            box(x, y + 20, a, b, color)
            if i < len(items) - 1:
                arrow(x + 200, x + 258, y + 62)
    d.text((1136 * S, 596 * S), URL, font=font(FONT_BOLD, 26), fill=GREEN, anchor="rs")
    return img.resize((W // S, H // S), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    home(example()).save(OUT / "home.png", optimize=True)
    n = counts()
    engineering(n).save(OUT / "engineering.png", optimize=True)
    (OUT / "meta.json").write_text(
        json.dumps(n, indent=1) + "\n"
    )  # what the card shows; a test checks it
    for p in sorted(OUT.glob("*.png")):
        print(p.name, p.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
