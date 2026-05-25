# Meta Events Manager (eventsmanager.facebook.com)

Meta's Pixel + Conversions API admin UI. Hostile to automation: React virtualization, obfuscated Tailwind-style class names, inner scroll containers that ignore `window.scrollTo`, and DOM elements that disappear/re-render between queries.

## TL;DR

Don't fight the UI. Use the **Graph API path** for Conversions API access tokens (sub-second, deterministic) and only fall back to UI scraping when an action genuinely requires it. When you must use the UI, see [`virtualized-scroll.md`](./virtualized-scroll.md) for the wheel-event recipe.

## URL patterns

```text
# Dataset (= Pixel — Meta renamed it) settings, the canonical entry point.
# Both dataset_id and business_id are required for stable rendering.
https://eventsmanager.facebook.com/events_manager2/list/dataset/{DATASET_ID}/settings?business_id={BUSINESS_ID}

# Overview tab
https://eventsmanager.facebook.com/events_manager2/list/dataset/{DATASET_ID}/overview?business_id={BUSINESS_ID}

# Test events tab
https://eventsmanager.facebook.com/events_manager2/list/dataset/{DATASET_ID}/test_events?business_id={BUSINESS_ID}
```

**URLs that DO NOT exist** (Meta will redirect to `/overview`):
- `?tab=conversions_api`
- `/settings/conversions-api-access-tokens`
- `/sources/integrate?dataset_id=…&integration_type=cloudbridge`

## Verifying the right dataset

Before any mutation, confirm you're on the intended dataset by reading the top-of-page header. The Settings page shows:

```text
{Dataset Name}     ID {DATASET_ID}
Overview  Test events  Actions  History  Settings
…
Owner: {Business Name}  {BUSINESS_ID}
```

JS check:

```javascript
const datasetId = document.body.innerText.match(/ID\s+(\d{10,})/)?.[1];
const owner = document.body.innerText.match(/Owner\s*\n?([A-Za-z &-]+)\s*\n?(\d+)/);
({ datasetId, ownerName: owner?.[1]?.trim(), ownerId: owner?.[2] });
```

Cross-brand contamination risk: if your account has multiple Meta Business portfolios (Hale, Spill, etc.), the wrong Business switcher dropdown at top-right will give you another brand's pixel under the same URL pattern. Always include `business_id` in the URL, never rely on the cookie default.

## Get a Conversions API access token — preferred path: Graph API

This sidesteps every UI problem. Requires either:
- A system-user access token with `ads_management` permission (best — never expires), or
- A user access token from Graph API Explorer with the same permission (60d expiry)

```bash
# Generate via Graph API (no UI required)
curl -X POST "https://graph.facebook.com/v19.0/${DATASET_ID}/conversions_api_access_tokens" \
  -d "access_token=${USER_OR_SYSTEM_USER_TOKEN}" \
  -d "name=Hale Website Webhook"
# Response: { "id": "...", "access_token": "EAA..." }
```

To **list existing tokens** on a dataset (don't double-generate if one already exists for the same purpose):

```bash
curl "https://graph.facebook.com/v19.0/${DATASET_ID}?fields=name,owner_business{name,id}&access_token=${TOKEN}"
```

The system-user token itself is also a valid Conversions API token (broader scope), so for many use cases you skip the dataset-scoped token entirely and use the system-user token directly.

## Fallback: UI scrape (only if you don't have a system-user token)

If you're stuck doing it via the dashboard, see [`virtualized-scroll.md`](./virtualized-scroll.md) for the wheel-event scroll pattern. Brief version:

1. Navigate to the canonical settings URL.
2. The Settings page is rendered inside an inner React-managed scrollable container (NOT `<body>`). `window.scrollTo` is a no-op.
3. Find the inner scroller (only one on this page; class names are obfuscated):
   ```javascript
   document.querySelector('[class*="x1odjw0f"]')
   // or by attribute-walk:
   Array.from(document.querySelectorAll('*')).find(el => {
     const s = getComputedStyle(el);
     return (s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 50;
   });
   ```
4. Settings page total inner-scroll height is ~4336px (verified 2026-05-24). Important section landmarks (in render order):
   - 0     — Matchable transaction rate
   - 600   — Traffic permissions (Allow / Block list)
   - 900   — Auto-tracking
   - 1300  — Linking (mobile app ID)
   - 1700  — Sharing (Business portfolios + Ad accounts)
   - 2100  — Dataset categories
   - 2500  — Set up through a partner integration
   - 2800  — Extend attribution uploads
   - 3100  — **Conversions API access tokens** (the "Generate access token" link lives here)
   - 3400  — Dataset Quality API
   - 3700  — In-store transactions

5. To reach the token section: use real wheel events via CDP (not `el.scrollTop = N` — React virtualization sometimes doesn't render content set this way). See `virtualized-scroll.md`.

## Conversions API: client-side + server-side dedup

When you wire CAPI server-side from your webhook, set `event_id` to a deterministic value (e.g. `purchase_<session_id>`) so Meta dedups against any client-side Pixel fire that ALSO uses the same `event_id`. Both events with the same `event_id` within a 7-day window are merged into a single conversion in Events Manager.

Required event fields:
- `event_name` (e.g. 'Purchase')
- `event_time` (Unix seconds)
- `event_id` (deterministic, for dedup)
- `action_source` ('website' for web events)
- `event_source_url` (the URL where conversion would have fired)
- `user_data.em` (SHA256-lowercased email — improves match quality)
- `user_data.fbp` / `user_data.fbc` (Pixel cookies, if you can capture them client-side and pass through metadata)
- `custom_data.value` + `custom_data.currency`

POST to `https://graph.facebook.com/v19.0/{PIXEL_ID}/events` with the `access_token`.

## Pitfalls I burned time on (2026-05-24)

- **Class names are useless for stable selectors.** Meta uses an atomic CSS system (`xw2csxc x1odjw0f xh8yej3 x18d9i69` etc.) that changes per release. Use `data-*` attributes (`data-sentry-component="KeyRow"`) or text-content matching instead.
- **`el.click()` fired via JS does NOT trigger React's onClick** for many of Meta's interactive elements. They listen for trusted MouseEvent only. Use coord-based `Input.dispatchMouseEvent` (the harness's `click(x, y)`).
- **`scrollIntoView()` requires the target to be in the DOM.** With React virtualization, the target may not exist until you've scrolled near it. The `find → scrollIntoView → click` flow fails on first attempt.
- **`element.scrollTop = N` set programmatically** does scroll, but Meta's React tree may not commit a re-render until a wheel/touch event fires. Set scrollTop AND dispatch a synthetic wheel event for reliable rendering.
- **The dataset_id and pixel_id are the same number.** Meta renamed "pixel" → "dataset" in 2023. Old `NEXT_PUBLIC_META_PIXEL_ID` env vars are still correct.
- **Meta blocks `<iframe>` embedding** and aggressively detects headless browsers. Use the user's real Chrome session via the browser-harness default CDP attach, never the `start-headless-local.sh` profile.

## See also

- [`virtualized-scroll.md`](./virtualized-scroll.md) — the working scroll-and-click recipe for the Settings page
- `../../interaction-skills/scrolling.md` — generic virtualized-container pattern (Meta is the prototype)
