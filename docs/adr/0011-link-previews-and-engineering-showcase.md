# ADR-0011: Link previews that never wake the app, and a public engineering showcase

- **Status:** Accepted
- **Date:** 2026-12-01

## Context
Pasting the link into chat apps (Discord, Slack, WhatsApp...) should show the hero/prediction page as a card. But the app is scale-to-zero:
a crawler hitting `/` would wake the whole stack just to read two meta tags, and while it is asleep Sablier answers *any* HTML request with its own
"waking up" page, which has no title, description or image. The project also needed a public, graphical explanation of how it was built.

## Decision
- **The gateway answers crawlers itself.** Caddy matches known preview user-agents (Discord, Twitter/X, Slack, Facebook, WhatsApp, Telegram,
  LinkedIn, Reddit, Mastodon, Bluesky, Signal, search engines) and serves static pages from `infra/gateway/preview/` that carry the Open Graph and
  Twitter card tags. The two card images (1200x630 PNG, drawn by `tools/make_og_images.py`) are served from `/og/*` for everyone. None of this
  wakes the stack; people still get the real app (or the waking page) as before.
- **The real pages carry the same tags** (`index.html`, `engineering.html`), so previews also work when the app is awake or the page is
  fetched another way; a test keeps the static and real tags identical.
- **Engineering showcase** at `/engineering.html`: static page rendered from two JSON files. `requirements.json` is *generated* from
  `docs/requirements.yaml` (plus counts from the repo), so the public requirement analysis cannot drift from the register; `engineering.json`
  holds the hand-written departments, stack and component details. Tests check that every code path linked to GitHub exists, every requirement id
  is real, every named test exists, and the headline numbers match the reports.
- **Zone picker** replaced the browser's `<datalist>`, which filters by what is typed and therefore hid every other zone once a value was
  present. The custom ARIA combobox always opens with all 263 zones.

## Consequences
- Crawlers (including search engines) see the card, not the full app; fine for a demo, and it keeps indexing from waking the server.
- Card images are generated on a developer machine (fonts) and committed; `og/meta.json` records the numbers drawn so a test fails when they
  go stale.
- Platforms cache previews: after changing a card, re-share with a new query string (`?v=2`) or use the platform's debugger to refresh.
