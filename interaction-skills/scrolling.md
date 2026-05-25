# Scrolling

Separate page scroll, nested containers, virtualized lists, and dropdown menus, and identify which element is actually consuming wheel events before scrolling.

## Probe first — is the page scrolling, or an inner container?

Before assuming `window.scrollTo()` works, test:

```javascript
const before = window.scrollY;
window.scrollTo(0, 500);
({ window_scrolls: window.scrollY !== before, scroll_y: window.scrollY });
```

If `window_scrolls: false`, you're inside a React/Angular/Vue app with an inner scroll container. `<body>` does not scroll. Look for the inner scroller:

```javascript
const inner = Array.from(document.querySelectorAll('*')).find(el => {
  const s = getComputedStyle(el);
  return (s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 50;
});
inner ? { sh: inner.scrollHeight, ch: inner.clientHeight, tag: inner.tagName } : null;
```

Once found, **mark it** so it survives re-renders:

```javascript
inner.setAttribute('data-bh-scroller', '1');
```

Re-query with `document.querySelector('[data-bh-scroller="1"]')` instead of re-walking the tree.

## `scrollTop = N` vs real wheel events

Two ways to advance an inner scroller:

**1. Programmatic** (`el.scrollTop = N`)
- Fast, deterministic
- Works for non-virtualized content
- **Fails on React-virtualized containers** — content beyond what's currently rendered won't appear because the framework doesn't see a real scroll signal

**2. Real wheel events via CDP**
- Slower (need waits between events)
- Triggers the full `wheel → scroll → render` chain that React's virtualization observes
- Required for: Meta Events Manager, Google Search Console, complex Notion pages, Linear issue lists, virtualized data grids generally

Recipe:

```python
from helpers import *
import time

# Center coord of the scroller
center = js("""
const el = document.querySelector('[data-bh-scroller="1"]');
if (!el) return null;
const r = el.getBoundingClientRect();
({ x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2) });
""")
CX, CY = center["x"], center["y"]

# Wheel down 300px (a typical trackpad scroll) and give React a render tick
def wheel(delta_y):
    cdp("Input.dispatchMouseEvent",
        type="mouseWheel", x=CX, y=CY,
        deltaX=0, deltaY=delta_y,
        pointerType="mouse")
    time.sleep(0.4)

# Scroll until target appears AND is in viewport
for _ in range(20):
    wheel(300)
    target = js("""
    const el = document.querySelector('YOUR_SELECTOR');
    if (!el) return null;
    const r = el.getBoundingClientRect();
    ({ in_view: r.top > 80 && r.bottom < 750 });
    """)
    if target and target["in_view"]:
        break
```

## React virtualization + click trap

After scrolling a virtualized container to put your target in view, you still face one more trap: **`element.click()` via JS often fails** in React trees because handlers check `event.isTrusted`. The element is in the DOM and visually clickable but the onClick doesn't fire.

Fix: use coord-based clicks via CDP (the harness's `click(x, y)` already does this):

```python
# After scrolling target into view
coords = js("""
const el = document.querySelector('YOUR_SELECTOR');
const r = el.getBoundingClientRect();
({ x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2) });
""")
click(coords["x"], coords["y"])  # CDP-based click — survives React's trusted-event check
```

**Symptom check**: if `t.click()` returns no error but the modal/handler never fires, you're hitting this trap. Switch to coord-based click.

## Dropdown menus / select-list popovers

Many React dropdowns mount the popover at the END of `<body>` (portal pattern), NOT as a child of the trigger. Two implications:

1. Querying `trigger.querySelector('li')` won't find the items — they live elsewhere
2. The popover may itself be its own scrollable container if the list is long

Recipe:

```javascript
// After opening the dropdown (click the trigger), find the popover:
const popovers = Array.from(document.querySelectorAll('[role="listbox"], [role="menu"], [role="dialog"]'));
const visible = popovers.filter(p => p.offsetWidth > 0 && getComputedStyle(p).display !== 'none');
visible[visible.length - 1];  // Most recently opened
```

## When all else fails: shortcut via the underlying API

If you're scraping a form, dashboard, or any single-page-app to perform an action (generate a token, save a setting, etc.), the same action almost always has an underlying REST/GraphQL endpoint. The browser's session cookies authenticate that endpoint directly. Recipe:

1. Open DevTools → Network tab in the user's real browser
2. Perform the action manually once
3. Look at the XHR/fetch that fires
4. Reproduce the request server-side using the same cookies/auth

For OAuth-protected APIs (Meta Graph, Google APIs, Stripe), the proper path is a system-user / service-account token — never scrape the UI. See `domain-skills/meta-events-manager/` for an example.
