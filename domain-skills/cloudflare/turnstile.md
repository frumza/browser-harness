# Cloudflare — Turnstile widget management

`https://api.cloudflare.com/client/v4/accounts/{account_id}/challenges/widgets` — create/read/update/delete Turnstile widgets. API-first. The dashboard UI is a React SPA that is genuinely hostile to headless drivers (see "Why not the dashboard" below); the API solves the same problem in one HTTP call.

## Do this first

**Skip the dashboard.** Two minutes of one-time token setup, then every Turnstile op is a `requests.post` away.

Precondition: a token with `Account · Turnstile · Edit` scope at `~/.claude/config.json` → `cloudflare.turnstile_token`. If missing, see "Token setup" below.

```python
import json, os, requests

CF = "https://api.cloudflare.com/client/v4"
cfg = json.load(open(os.path.expanduser("~/.claude/config.json")))["cloudflare"]
TOKEN = cfg["turnstile_token"]
ACCOUNT_ID = cfg["account_id"]
H = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
```

## Create a widget

```python
def create_widget(name: str, domains: list[str], mode: str = "managed",
                  bot_fight_mode: bool = True) -> dict:
    """
    mode: "managed" | "non-interactive" | "invisible"
    Returns { sitekey, secret, name, mode, domains, ... }.
    """
    payload = {
        "name": name,
        "domains": domains,
        "mode": mode,
        "bot_fight_mode": bot_fight_mode,
        "region": "world",
    }
    r = requests.post(f"{CF}/accounts/{ACCOUNT_ID}/challenges/widgets",
                      headers=H, json=payload, timeout=15)
    r.raise_for_status()
    data = r.json()
    assert data["success"], data
    return data["result"]

w = create_widget("dastaanstories.com demo gate", ["dastaanstories.com"])
print("sitekey:", w["sitekey"])
print("secret:", w["secret"])  # store this; the secret is shown ONCE on create
```

## Rotate the secret

```python
def rotate_secret(sitekey: str, invalidate_immediately: bool = False) -> str:
    payload = {"invalidate_immediately": invalidate_immediately}
    r = requests.post(
        f"{CF}/accounts/{ACCOUNT_ID}/challenges/widgets/{sitekey}/rotate_secret",
        headers=H, json=payload, timeout=15,
    )
    r.raise_for_status()
    return r.json()["result"]["secret"]
```

## List + delete

```python
def list_widgets() -> list[dict]:
    r = requests.get(f"{CF}/accounts/{ACCOUNT_ID}/challenges/widgets",
                     headers=H, timeout=15)
    r.raise_for_status()
    return r.json()["result"]

def delete_widget(sitekey: str) -> None:
    r = requests.delete(f"{CF}/accounts/{ACCOUNT_ID}/challenges/widgets/{sitekey}",
                        headers=H, timeout=15)
    r.raise_for_status()
```

## Bind the secret to your worker / pages project

```bash
# CF Pages
echo "$SECRET" | wrangler pages secret put TURNSTILE_SECRET \
    --project-name=<your-project>

# Workers
echo "$SECRET" | wrangler secret put TURNSTILE_SECRET --name=<your-worker>
```

The sitekey is public and goes in your front-end (data-sitekey attribute on `<div class="cf-turnstile">`).

## Token setup (one-time, ~3 min)

`wrangler`'s default token is account-wide read; Turnstile mutations need explicit scope.

1. Open `https://dash.cloudflare.com/profile/api-tokens`
2. **Create Token** → **Create Custom Token**
3. Name: `turnstile-edit`
4. Permissions: **Account · Turnstile · Edit**
5. Account Resources: **Include · <your account>**
6. TTL: blank (no expiry)
7. Click **Continue to summary** → **Create Token** → copy the token shown
8. Save (atomic write, fcntl-locked if your config is shared across parallel agents):

```bash
python3 -c "
import json, os
p = os.path.expanduser('~/.claude/config.json')
c = json.load(open(p))
c['cloudflare'] = c.get('cloudflare', {})
c['cloudflare']['turnstile_token'] = '<paste-token>'
c['cloudflare']['account_id'] = '<paste-account-id>'   # find in dash URL: /<account_id>/
json.dump(c, open(p, 'w'), indent=2)
print('saved')
"
```

Account ID is the 32-hex-char string after `dash.cloudflare.com/` in any dashboard URL.

## Why not the dashboard (codified 2026-05-22)

The Turnstile dashboard is a React SPA where:

- The "Add widget" and "Add Hostnames" buttons need `material_click()` (50ms gap) — the zero-gap `click()` silently no-ops, indistinguishable from "click landed but page didn't react." See `interaction-skills/material-ui.md`.
- The hostname picker dialog has two parallel inputs (custom-hostname free-text + existing-hostnames searchable list) and the visible "Add" links are six identical buttons in a virtualized list. DOM-walking to the correct row requires `getBoundingClientRect()`-based row detection and is fragile across CF's UI refreshes.
- The save button only enables after a hostname is selected, and that state lives in a React store that resists programmatic input setters unless you use the native `Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set` pattern.

20 minutes wasted = a `cloudflare/turnstile.md` skill ≈ ~100x payoff on the next time. The API path above is 5 lines.

## See also

- `cloudflare/dns-edit.md` — same API-first pattern for DNS records
- `interaction-skills/material-ui.md` — `material_click` / `material_type` reference
- Turnstile API reference: https://developers.cloudflare.com/api/operations/turnstile-widget-list-turnstile-widgets
