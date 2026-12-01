# ADR-0013: Rate limits per visitor behind the gateway

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
nginx limited requests per source address. Behind Tailscale Funnel and the scale-to-zero gateway every request reaches nginx from the gateway's
address, so the "5 requests per second per visitor" limit was really one bucket for the whole internet: one heavy user could 429 everyone
(found while load-testing the live site).

## What Funnel sends (measured on the home lab)
A request through Funnel arrives at the gateway with `X-Forwarded-For: <client address>`. A client-supplied `X-Forwarded-For` was **replaced**, not
appended to; `X-Real-Ip` is passed through untouched (so it is client-controlled and must not be trusted); `Forwarded` is dropped. Tailnet requests also
carry `Tailscale-User-*` identity headers. (The probe used my own tailnet client; for anonymous public visitors Tailscale documents the same header
carrying the visitor's address.)

## Decision
- **Caddy** trusts `X-Forwarded-For` from private addresses only (`trusted_proxies static private_ranges`) and reads it strictly right to left
  (`trusted_proxies_strict`), so `{client_ip}` is the visitor even if one tries to prepend fake hops.
- Caddy sends it on as **`X-Client-IP`** with `header_up`, which replaces anything the visitor sent, and strips the `Tailscale-User-*` headers.
- **nginx** keys both rate-limit zones on `$client_key`: `X-Client-IP` when it looks like an address, the socket address otherwise (local development).
  nginx is reachable only through the gateway in production, so it can trust the header.

## Verified
Through the real gateway with simulated Funnel headers: one visitor bursting 40 calls got 11 served and 29 limited while another visitor was served;
rotating a fake `X-Client-IP` on every call changed nothing (29 limited); prepending fake `X-Forwarded-For` entries changed nothing; a request with no
forwarded header still works. The CI smoke test now repeats the per-visitor check on every build.

## Consequences
- Visitors behind one shared address (an office, mobile carrier NAT) share a bucket, which is how per-address limiting always works.
- If the gateway were ever exposed without a trusted proxy in front, `trusted_proxies` would have to be revisited: the trust assumption is "only Funnel
  and local processes can reach port 8095".
