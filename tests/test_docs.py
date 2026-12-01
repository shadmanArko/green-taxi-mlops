"""Documentation must not rot: every relative link resolves and every ADR is indexed."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
LINK = re.compile(r"\]\(([^)\s]+)\)")


def relative_links(md: Path) -> list[str]:
    text = re.sub(r"```.*?```", "", md.read_text(), flags=re.S)  # ignore code blocks
    return [
        link
        for link in LINK.findall(text)
        if not link.startswith(("http://", "https://", "mailto:", "#", "<"))
    ]


def test_every_relative_link_resolves() -> None:
    broken = []
    for md in DOCS:
        for link in relative_links(md):
            target = (md.parent / link.split("#")[0]).resolve()
            if not target.exists():
                broken.append(f"{md.relative_to(ROOT)} -> {link}")
    assert not broken, "\n".join(broken)


def test_every_adr_is_in_the_index() -> None:
    index = (ROOT / "docs" / "adr" / "README.md").read_text()
    adrs = sorted(p.name for p in (ROOT / "docs" / "adr").glob("0*.md"))
    assert adrs and all(name in index for name in adrs)


def test_readme_documents_the_live_link_and_model_card() -> None:
    readme = (ROOT / "README.md").read_text()
    assert "homelab.tailc055f3.ts.net:10000" in readme
    assert "docs/model-card.md" in readme and "docs/architecture.md" in readme


def test_model_card_numbers_match_the_reports() -> None:
    import json

    stats = json.loads((ROOT / "reports" / "model_card_stats.json").read_text())
    card = (ROOT / "docs" / "model-card.md").read_text()
    overall = stats["overall"]
    assert f"{overall['rmse']:.2f}" in card and f"{overall['mae']:.2f}" in card
    assert f"{stats['test_trips']:,}".replace(",", " ") in card
    for source in ("observed", "estimated"):
        assert f"{stats['by_distance_source'][source]['rmse']:.2f}" in card
