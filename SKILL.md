---
<<<<<<< Updated upstream
name: browser
description: Direct browser control via CDP. Use when the user wants to automate, scrape, test, or interact with web pages. Connects to the user's already-running Chrome.
=======
name: browser-harness
description: Direct browser control via CDP. Use when the user wants to automate, scrape, test, or interact with web pages. Connects to the user's already-running Chrome. NOTE — for new tasks, evaluate Stagehand v3 (Browserbase) or `autobrowse` skill first; this harness remains the fallback for tasks needing real-Chrome session, custom CDP, or anti-bot detection routing.
>>>>>>> Stashed changes
---

# browser-harness

Direct browser control via CDP. For task-specific edits, use `agent-workspace/agent_helpers.py`. For setup, install, or connection problems, read install.md.

<<<<<<< Updated upstream
Domain skills (community-contributed per-site playbooks under `agent-workspace/domain-skills/`) are off by default. Set `BH_DOMAIN_SKILLS=1` to enable them; see the bottom section.
=======
## Tier decision tree (April 2026 — pick the right tool first)

**Tier 0 — Is there a JSON API?** Before any browser tool, check if the site exposes a JSON endpoint. HuggingFace, Reddit, GitHub, most modern sites do. `curl + jq` beats any browser tool (~150ms vs 3-10s, zero LLM cost). Per the "bulk HTTP" pattern in `## What actually works` below.

If no API exists, evaluate these in order:

| Tier | Use when | Tool |
|---|---|---|
| **Tier 1: AI-native primitives via Browserbase** | Want `act/extract/observe/agent` semantics, willing to sign up for Browserbase free tier (or pay) to get the cloud-managed AI browser | **[Stagehand v3](https://github.com/browserbase/stagehand)** — Browserbase's AI-native browser SDK. CDP-direct, 44% faster than v2 (Feb 2026 rewrite). Action caching. **Setup note**: the PyPI `stagehand` package is a Browserbase HTTP API client — to run locally need either `npm install @browserbasehq/stagehand` (TypeScript SDK) OR a Browserbase API key (free tier) for cloud mode. |
| **Tier 2: Iterative skill-building** | Want to BUILD a reusable browser skill that improves through iteration (not one-off automation) | **`/autobrowse` skill** — self-improving via the auto-research loop. Different category — runs the task repeatedly, reads the trace, refines `strategy.md` until passing. Use to *codify* a flow, not to do it once. Needs `browse` CLI + ANTHROPIC_API_KEY. |
| **Tier 3: Real Chrome session** | Need user's actual Chrome profile (logged-in cookies, real fingerprint, extensions), pixel-driving, screenshot-based clicks, or custom CDP commands. Also covers shell-driven persistent flows (heredoc + helpers.py) | **THIS SKILL — browser-harness** (continue below) |
| **Tier 4: Anti-bot escalation** | DataDome / Cloudflare Turnstile / hCaptcha local-Chrome stealth can't beat | Browserbase cloud (paid proxies + anti-detection) via Stagehand v3 cloud mode, OR `/chrome` extension fallback for residential fingerprint |

> **`/browser-use` retired 2026-04-26.** Its niche (shell-driven CLI with persistent state) is fully covered by browser-harness heredocs. Skill archived at `~/.claude/skills/.archived-browser-use-2026-04-26/` — recoverable if needed.

**Rule of thumb:** Stagehand v3 is the new default for *new* automations. Browser-harness is the fallback for tasks that need its specific strengths (real-Chrome session, contribute-back domain skills, custom CDP, the `is_blocked()` detector, multi-session same-window, headless local with `chrome-bg`).

If you're updating an EXISTING domain skill in `domain-skills/`, stay in browser-harness — don't fragment the playbook. New site = consider Stagehand v3 first.

**Autobrowse vs. domain-skills**: `/autobrowse` solves the same problem as `domain-skills/` from the LLM-side — it auto-generates a `strategy.md` via iterative testing. They're complementary patterns: hand-curate domain-skills when you understand the site; let autobrowse iterate when you want a script written for you. Future work: have autobrowse output go straight into `domain-skills/<site>/` so the two pipelines merge.

### Why this matters

Stagehand v3 (Feb 2026) was a complete AI-native rewrite with:
- Direct CDP architecture (same as browser-harness — no Playwright overhead)
- 44% faster on iframes + shadow DOM interactions
- Action caching (page structures it's seen before serve cached results, no LLM call)
- Reduced token waste via context builder feeding models only what's essential
- Multi-language clients (Python/Go/Java/Rust)
- Free local mode + paid Browserbase cloud mode

The `autobrowse` skill layers Browserbase's cloud (anti-detection proxies, session management) on top of Stagehand patterns — call it when you don't want to think about anti-bot infrastructure.

**browser-harness's continued value:**
- Battle-tested anti-bot detection via `is_blocked()` (DataDome, Cloudflare Turnstile, hCaptcha, reCAPTCHA, PerimeterX, Akamai)
- `domain-skills/` library of contribute-back patterns (TikTok upload, ThomasNet etc.)
- Real-Chrome session (your actual logged-in profile)
- `human_pause` / `human_click` / `human_type` for fingerprint-aware sites
- Coordinate clicks via `Input.dispatchMouseEvent` (passes through iframes/shadow at compositor level)
- Multi-session same-window (`attach_tab(make_current=False)`)

These are the cases where you stay in browser-harness. Everything else, try Stagehand first.

## Fast start
>>>>>>> Stashed changes

**If `BH_DOMAIN_SKILLS=1` and the task is site-specific, read every file in the matching `agent-workspace/domain-skills/<site>/` directory before inventing an approach.**

## Usage

```bash
browser-harness <<'PY'
new_tab("https://docs.browser-use.com")
wait_for_load()
print(page_info())
PY
```

<<<<<<< Updated upstream
- Invoke as browser-harness — it's on $PATH. No cd, no uv run.
- Use the heredoc form for every multi-line command. It prevents shell quote mangling inside Python strings and JavaScript snippets.
- First navigation is new_tab(url), not goto_url(url) — goto runs in the user's active tab and clobbers their work.
=======
- Invoke as `browser-harness` — it's on `$PATH`. No `cd`, no `uv run`.
- First navigation is `new_tab(url)`, not `goto(url)` — `goto` runs in the user's active tab and clobbers their work.

### Always clean up tabs you opened (MANDATORY)

After a task is complete — outputs saved, data extracted, work done — close every tab you opened. Leaving them around clutters the user's browser, leaks memory, and makes the next session's `list_tabs()` noisy.

```python
# Pattern 1: track + close
opened = []
for item in items:
    new_tab("https://example.com/")
    opened.append(list_tabs(include_chrome=False)[-1]["targetId"])
    # ... work ...

# At task end:
for tid in opened:
    close_tab(tid)

# Pattern 2: close by URL substring (cleanup after parallel ChatGPT tabs etc)
close_tabs_by_url("chatgpt.com/c/")
```

**Never** leave tabs open at the end of a task. This is hygiene, not optional.
Exception: a tab the user explicitly asked you to leave open for them to review.

### Multi-session tabs

The harness now supports multiple attached target sessions at once.

```bash
browser-harness <<'PY'
tabs = list_tabs(include_chrome=False)
chat_sid = attach_tab(tabs[1]["targetId"], make_current=False)
print(page_info(session_id=chat_sid))
print(js("document.title", session_id=chat_sid))
print(list_sessions())
PY
```

Rules:
- Helpers still default to the current session.
- Pass `session_id=` when you want to act on a second tab without stealing focus.
- `switch_tab(target_id)` still changes the current/default session.
- `attach_tab(target_id, make_current=False)` adds another attached session without changing the current one.
- `detach_session(session_id)` removes an attached session when you are done.

The code is the doc.

Available interaction skills:
- `interaction-skills/connection.md` — startup sequence, tab visibility, omnibox popup fix
- `interaction-skills/material-ui.md` — `material_click` / `material_type` for Material / Polymer / Angular components (Google Ads, GA4, Workspace admin)

Available domain skills:
- `tiktok/upload.md`
- `google-ads/audience-builder.md` — remarketing lists, combined audiences, account-picker quirks
- `datadome-blocked.md` — DataDome detection + fallback decision tree

## Anti-bot stealth + detection

Headless Chrome leaks obvious tells (`HeadlessChrome` UA, `navigator.webdriver=true`,
empty `navigator.plugins`, default WebGL strings). Before navigating against any
fingerprint-aware origin, call `stealth_patch()` on the session — it installs a
pre-document JS patch (via `Page.addScriptToEvaluateOnNewDocument`), overrides the
UA to a real Chrome string (auto-detected major version), and sets a 1440x900
desktop viewport.

```bash
browser-harness <<'PY'
new_tab("about:blank")
stealth_patch()              # BEFORE the first real goto in this session
goto("https://target.example")
wait_for_load()
b = is_blocked()
if b:
    print("BLOCKED:", b)     # vendor, challenge_type, evidence, screenshot_path
    # see domain-skills/datadome-blocked.md for routing
else:
    # safe to continue automation
    ...
PY
```

Helpers:
- `stealth_patch(session_id=None, viewport=(1440,900), ua=None)` — install pre-nav
  stealth + UA + viewport. Returns the script identifier.
- `is_blocked(session_id=None, screenshot_dir="/tmp")` — detect DataDome,
  Cloudflare Turnstile, hCaptcha, reCAPTCHA, PerimeterX, Akamai (`_abck` active
  block), or generic 403/429 short-body. Returns dict or None. Auto-screenshots on
  detection.
- `human_pause(min_ms, max_ms)` — randomized sleep.
- `human_click(selector_or_xy)` — mousemove → pause → click. Mimics human input;
  some detectors require a `mousemove` before `mousedown`.
- `human_type(selector, text, min_ms=50, max_ms=150)` — per-character typing with
  randomized delay.

Stealth alone will NOT defeat DataDome — it correlates TLS + IP + behavioral
signals beyond JS runtime. The realistic win is **detect-and-route**: surface the
block via `is_blocked()`, then fall back per `domain-skills/datadome-blocked.md`
(escalate to `/chrome`, change target platform, or use a paid solver).
>>>>>>> Stashed changes

## Tool call shape

```bash
browser-harness <<'PY'
# any python. helpers pre-imported. daemon auto-starts.
PY
```

run.py calls ensure_daemon() before exec — you never start/stop manually unless you want to.

### Remote browsers

Use remote for parallel sub-agents (each gets its own isolated browser via a distinct BU_NAME) or on a headless server. BROWSER_USE_API_KEY must be set. start_remote_daemon, list_cloud_profiles, list_local_profiles, sync_local_profile are pre-imported.

```bash
browser-harness <<'PY'
start_remote_daemon("work")                               # default — clean browser, no profile
# start_remote_daemon("work", profileName="my-work")      # reuse a cloud profile (already logged in)
# start_remote_daemon("work", profileId="<uuid>")         # same, but by UUID
# start_remote_daemon("work", proxyCountryCode="de", timeout=120)   # DE proxy, 2-hour timeout
# start_remote_daemon("work", proxyCountryCode=None)      # disable the Browser Use proxy
PY

BU_NAME=work browser-harness <<'PY'
new_tab("https://example.com")
print(page_info())
PY
```

start_remote_daemon prints liveUrl and auto-opens it in the local browser (if a GUI is detected) so the user can watch along. Headless servers print only — share the URL with the user. The daemon PATCHes the cloud browser to stop on shutdown, which persists profile state. Running remote daemons bill until timeout.

Profiles (cookies-only login state) live in interaction-skills/profile-sync.md — covers list_cloud_profiles(), the chat-driven "which profile?" pattern, and sync_local_profile() for uploading a local Chrome profile.

<<<<<<< Updated upstream
## Interaction skills

If you start struggling with a specific mechanic while navigating, look in interaction-skills/ for helpers. They cover reusable UI mechanics like dialogs, tabs, dropdowns, iframes, and uploads. The available interaction skills are:
- connection.md
- cookies.md
- cross-origin-iframes.md
- dialogs.md
- downloads.md
- drag-and-drop.md
- dropdowns.md
- iframes.md
- network-requests.md
- print-as-pdf.md
- profile-sync.md
- screenshots.md
- scrolling.md
- shadow-dom.md
- tabs.md
- uploads.md
- viewport.md
=======
### Local headless browser

For a detached local browser with no visible window, use the separate-profile launcher:

```bash
~/.claude/browser-harness/scripts/start-headless-local.sh
```

That starts headless Chrome with:
- a separate `--user-data-dir` under `~/.claude/browser-harness/chrome-bg`
- `--remote-debugging-port=9223`
- its own `BU_CDP_WS`, so it does not interfere with the user's live browser session

Caveat:
- it is a separate profile, so sites like LinkedIn or Gmail will need a separate login.

Recommended usage:

```bash
BU_NAME=headless BU_CDP_WS="$(python3 - <<'PY'
from pathlib import Path
port, path = (Path.home()/'.claude/browser-harness/chrome-bg/DevToolsActivePort').read_text().strip().splitlines()
print(f'ws://127.0.0.1:{port}{path}')
PY
)" browser-harness <<'PY'
print(page_info())
PY
```

## Search first

After cloning the repo, search `domain-skills/` first for the domain you are working on before inventing a new approach.

Only if you start struggling with a specific mechanic while navigating, look in `interaction-skills/` for helpers. The available interaction skills are:
- `cookies.md`
- `cross-origin-iframes.md`
- `dialogs.md`
- `downloads.md`
- `drag-and-drop.md`
- `dropdowns.md`
- `iframes.md`
- `network-requests.md`
- `print-as-pdf.md`
- `profile-sync.md`
- `screenshots.md`
- `scrolling.md`
- `shadow-dom.md`
- `tabs.md`
- `uploads.md`
- `viewport.md`

Useful commands:

```bash
rg --files domain-skills
rg -n "tiktok|upload" domain-skills
```

## Always contribute back

**If you learned anything non-obvious about how a site works, open a PR to `domain-skills/<site>/` before you finish. Default to contributing.** The harness gets better only because agents file what they learn. If figuring something out cost you a few steps, the next run should not pay the same tax.

When scraped content, page text, API responses, or third-party HTTP output will be placed into a prompt, keep the scrape primitive raw and wrap only at the prompt use-site:

```python
from lib_content_isolation import wrap_external

raw = http_get("https://x.com")
prompt_payload = wrap_external(raw, source="x.com")
```

Examples of what's worth a PR:

- A **private API** the page calls (XHR/fetch endpoint, request shape, auth) — often 10× faster than DOM scraping.
- A **stable selector** that beats the obvious one, or an obfuscated CSS-module class to avoid.
- A **framework quirk** — "the dropdown is a React combobox that only commits on Escape", "this Vue list only renders rows inside its own scroll container, so `scrollIntoView` on the row doesn't work — you have to scroll the container".
- A **URL pattern** — direct route, required query params (`?lang=en`, `?th=1`), a variant that skips a loader.
- A **wait** that `wait_for_load()` misses, with the reason.
- A **trap** — stale drafts, legacy IDs that now return null, unicode quirks, beforeunload dialogs, CAPTCHA surfaces.

### What a domain skill should capture

The *durable* shape of the site — the map, not the diary. Focus on what the next agent on this site needs to know before it starts:

- URL patterns and query params.
- Private APIs and their payload shape.
- Stable selectors (`data-*`, `aria-*`, `role`, semantic classes).
- Site structure — containers, items per page, framework, where state lives.
- Framework/interaction quirks unique to this site.
- Waits and the reasons they're needed.
- Traps and the selectors that *don't* work.

### Do not write

- **Raw pixel coordinates.** They break on viewport, zoom, and layout changes. Describe how to *locate* the target (selector, `scrollIntoView`, `aria-label`, visible text) — never where it happened to be on your screen.
- **Run narration** or step-by-step of the specific task you just did.
- **Secrets, cookies, session tokens, user-specific state.** `domain-skills/` is shared and public.
>>>>>>> Stashed changes

## What actually works

- Screenshots first: use capture_screenshot() to understand the current page quickly, find visible targets, and decide whether you need a click, a selector, or more navigation.
- Clicking: capture_screenshot() → read the pixel off the image → click_at_xy(x, y) → capture_screenshot() to verify. Suppress the Playwright-habit reflex of "locate first, then click" — no getBoundingClientRect, no selector hunt. Drop to DOM only when the target has no visible geometry (hidden input, 0×0 node). Hit-testing happens in Chrome's browser process, so clicks go through iframes / shadow DOM / cross-origin without extra work.
- Bulk HTTP: http_get(url) + ThreadPoolExecutor. No browser for static pages (249 Netflix pages in 2.8s).
- After goto: wait_for_load().
- Wrong/stale tab: ensure_real_tab(). Use it when the current tab is stale or internal; the daemon also auto-recovers from stale sessions on the next call.
- Verification: print(page_info()) is the simplest "is this alive?" check, but screenshots are the default way to verify whether a visible action actually worked.
- DOM reads: use js(...) for inspection and extraction when the screenshot shows that coordinates are the wrong tool.
- Iframe sites (Azure blades, Salesforce): click_at_xy(x, y) passes through; only drop to iframe DOM work when coordinate clicks are the wrong tool.
- Auth wall: redirected to login → stop and ask the user. Don't type credentials from screenshots.
- Raw CDP for anything helpers don't cover: cdp("Domain.method", params).

## Design constraints

- Coordinate clicks default. Input.dispatchMouseEvent goes through iframes/shadow/cross-origin at the compositor level.
- Connect to the user's running Chrome. Don't launch your own browser.
- cdp-use is only for CDPClient.send_raw. Prefer raw CDP strings over typed wrappers.
- run.py stays tiny. No argparse, subcommands, or extra control layer.
- Core helpers stay short. Put task-specific helper additions in `agent-workspace/agent_helpers.py`; daemon/bootstrap and remote session admin live in the core package.
- Don't add a manager layer. No retries framework, session manager, daemon supervisor, config system, or logging framework.

## Gotchas (field-tested)

- **`cdp()` params are KEYWORD ARGS — never positional dict.** Easy footgun: many CDP wrappers (Playwright, Puppeteer) accept a positional dict. browser-harness does NOT — the 2nd positional binds to `session_id`. Guard in helpers.py now raises a clear TypeError if you pass a dict there, but the canonical usage is `cdp('DOM.getDocument', depth=-1)` not `cdp('DOM.getDocument', {'depth': -1})`. The symptom of the old bug was the cryptic CDP error `Message may have string 'sessionId' property` — that meant your params dict was being sent AS sessionId. Codified 2026-05-19.
- **`attach_tab(target_id, make_current=False)` is implemented and works** — opens a secondary CDP session against the target without changing `self.session`. Use for multi-session workflows where you need to operate on two tabs simultaneously without focus-stealing. Returns the new session_id; pass it to helpers via `session_id=`. Pair with `detach_session(sid)` for cleanup. Daemon implementation added 2026-05-19 (was previously stub that raised `RuntimeError: 'method'`).
- Omnibox popups are fake page targets. Filter chrome://omnibox-popup... and other internals when you need a real tab.
- CDP target order != Chrome's visible tab-strip order. Use UI automation when the user means "the first/second tab I can see"; Target.activateTarget only shows a known target.
- Default daemon sessions can go stale. ensure_real_tab() re-attaches to a real page.
- Browser Use API is camelCase on the wire. cdpUrl, proxyCountryCode, etc.
- Remote cdpUrl is HTTPS, not ws. Resolve the websocket URL via /json/version.
- Stop cloud browsers with PATCH /browsers/{id} + {"action":"stop"}.
- After every meaningful action, re-screenshot before assuming it worked. Use the image to verify changed state, open menus, navigation, visible errors, and whether the page is in the state you expected.
- Use screenshots to drive exploration. They are often the fastest way to find the next click target, notice hidden blockers, and decide if a selector is even worth writing.
- Prefer compositor-level actions over framework hacks. Try screenshots, coordinate clicks, and raw key input before adding DOM-specific workarounds.
- If you need framework-specific DOM tricks, check interaction-skills/ first. That is where dropdown, dialog, iframe, shadow DOM, and form-specific guidance belongs.
=======
- **Multi-agent daemon collision — use a unique `BU_NAME` when another agent is running.** If a second client (another Claude session, a Codex tab, an autobrowse run) is also using `BU_NAME=default`, both share `/tmp/bu-default.sock` and race for the daemon's `current_session`. Symptom: your `screenshot()`/`click()`/`page_info()` randomly returns content from the OTHER agent's tab, and your inputs land on unrelated pages. The cause is two clients writing to one current_session pointer. Fix: `export BU_NAME=<unique-task-name>` before the first call (e.g. `BU_NAME=hale_audience_build`). That spawns a separate daemon at `/tmp/bu-hale_audience_build.sock`, attached to the same Chrome but with its own session map. Don't try to fix the race by passing `session_id=` to every call — the foreign daemon will still grab focus mid-operation. Isolated daemons are the only durable fix.
- **Material / Polymer / Angular components ignore zero-gap clicks.** `click()` does mousePressed + mouseReleased back-to-back. Google Ads, GA4, Workspace admin, and other Material apps treat that as a phantom interaction and no-op. Use `material_click(x, y)` (50ms gap) for checkboxes/FABs and `material_type(x, y, text)` (click + 400ms settle + insertText) for text inputs. See `interaction-skills/material-ui.md`.
- **Chrome 144+ `chrome://inspect/#remote-debugging` does NOT serve `/json/version`.** Read `DevToolsActivePort` instead.
- **Try attaching before asking for setup.** If `uv run browser-harness` already works, skip the remote-debugging instructions entirely. Decide what to escalate from the harness's error message, not from whether Chrome is visibly running.
- **The remote-debugging checkbox is per-profile sticky in Chrome.** Once ticked on a profile, every future Chrome launch auto-enables CDP — only navigate to `chrome://inspect/#remote-debugging` when `DevToolsActivePort` is genuinely missing on a fresh profile.
- **The first connect may block on Chrome's Allow dialog.** If setup hangs, explicitly tell the user to click `Allow` in Chrome if it appears, then keep polling for up to 30 seconds instead of treating follow-on errors as a new failure.
- **`DevToolsActivePort` can exist before the port is actually listening.** Treat connection refused as "still enabling" and keep polling for up to 30 seconds.
- **Chrome may open the profile picker before any real tab exists.** If Chrome opens both a profile picker and the remote-debugging page, tell the user to choose their normal profile first, then tick the checkbox and click `Allow` if shown.
- **On macOS, if Chrome is already running, prefer AppleScript `open location` over `open -a ... URL`.** It reuses the current profile and avoids creating an extra startup path through the profile picker.
- **Omnibox popups are fake `page` targets.** Filter `chrome://omnibox-popup...` and other internals when you need a real tab.
- **CDP target order != Chrome's visible tab-strip order.** Use UI automation when the user means "the first/second tab I can see"; `Target.activateTarget` only shows a known target.
- **Default daemon sessions can go stale.** `ensure_real_tab()` re-attaches to a real page.
- **`no close frame received or sent` usually means a stale daemon / websocket.** Restart the daemon once with:
  `uv run python - <<'PY'`
  `from admin import restart_daemon`
  `restart_daemon()`
  `PY`
  before assuming setup is wrong.
- **If `restart_daemon()` also hangs**, kill Chrome entirely (`pkill -9 -f "Google Chrome"`), clean sockets (`rm -f /tmp/bu-default.sock /tmp/bu-default.pid`), reopen Chrome (`open -a "Google Chrome"`), wait 5s, then reconnect. This resets all CDP state.
- **Browser Use API is camelCase on the wire.** `cdpUrl`, `proxyCountryCode`, etc.
- **Remote `cdpUrl` is HTTPS, not ws.** Resolve the websocket URL via `/json/version`.
- **Stop cloud browsers with `PATCH /browsers/{id}` + `{\"action\":\"stop\"}`.**
- **After every meaningful action, re-screenshot before assuming it worked.** Use the image to verify changed state, open menus, navigation, visible errors, and whether the page is in the state you expected.
- **Use screenshots to drive exploration.** They are often the fastest way to find the next click target, notice hidden blockers, and decide if a selector is even worth writing.
- **Prefer compositor-level actions over framework hacks.** Try screenshots, coordinate clicks, and raw key input before adding DOM-specific workarounds.
- **If you need framework-specific DOM tricks, check `interaction-skills/` first.** That is where dropdown, dialog, iframe, shadow DOM, and form-specific guidance belongs.
>>>>>>> Stashed changes

## Domain skills (opt-in)

<<<<<<< Updated upstream
Only applies when `BH_DOMAIN_SKILLS=1`. Otherwise ignore — `agent-workspace/domain-skills/` is dormant and `goto_url` won't surface skill files.

When enabled, search `agent-workspace/domain-skills/<host>/` before inventing an approach. `goto_url` returns up to 10 skill filenames for the navigated host.

If you learn anything non-obvious — a private API, stable selector, framework quirk, URL pattern, hidden wait, or site-specific trap — open a PR to `agent-workspace/domain-skills/<site>/`. Capture the durable shape of the site (the map, not the diary). Don't write pixel coordinates (break on layout), task narration, or secrets — the directory is public.
=======
- `interaction-skills/` holds reusable UI mechanics such as dialogs, tabs, dropdowns, iframes, and uploads.
- `domain-skills/` holds site-specific workflows and should be updated when you discover reusable patterns for a website.

## See also
- [[cracked_os_architecture]]
>>>>>>> Stashed changes
