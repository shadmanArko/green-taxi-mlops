"""The gateway must tell nginx who the visitor is, and not believe visitors who lie about it."""

from pathlib import Path

CADDY = (Path(__file__).resolve().parents[1] / "infra/gateway/Caddyfile").read_text()


def test_only_private_peers_are_trusted_and_the_chain_is_read_strictly() -> None:
    servers = CADDY.split("servers {", 1)[1].split("}", 1)[0]
    assert (
        "trusted_proxies static private_ranges" in servers
    )  # Funnel reaches us from a private address
    assert "trusted_proxies_strict" in servers  # right to left: a visitor cannot prepend fake hops


def test_every_proxied_route_sets_the_client_address_and_strips_identity_headers() -> None:
    proxies = CADDY.split("reverse_proxy web:8080")[1:]
    assert len(proxies) == 2  # the API route and the browser route
    for block in proxies:
        block = block.split("\n\t\t}", 1)[0]  # up to the closing brace of the reverse_proxy block
        assert "header_up X-Client-IP {client_ip}" in block  # replaces anything the visitor sent
        for header in ("User-Login", "User-Name", "User-Profile-Pic", "Headers-Info"):
            assert f"header_up -Tailscale-{header}" in block


def test_preview_and_health_routes_do_not_depend_on_the_client_address() -> None:
    crawler = CADDY.split("@crawler", 1)[1].split("@api", 1)[0]
    assert "X-Client-IP" not in crawler and "reverse_proxy" not in crawler
