# Meta Events Manager — virtualized inner-scroll pattern

**Problem:** The Settings page (and several others in `eventsmanager.facebook.com`) puts its content inside a React-virtualized inner scroll container with `overflow-y: auto`. Several common automation patterns fail:

| Pattern | Outcome |
|---|---|
| `window.scrollTo(0, N)` | No-op — `<body>` doesn't scroll |
| `scrollByWindow(...)` from harness | No-op |
| `element.scrollIntoView()` after JS query | Element not in DOM yet (virtualized) |
| `element.scrollTop = N` on the inner scroller | Scrolls, but React may not render new content until a wheel event fires |
| `target.click()` (JS) | React's onClick handlers reject non-trusted events |

## Working recipe (verified 2026-05-24)

Use real wheel events dispatched via CDP `Input.dispatchMouseEvent` of type `mouseWheel`, then coord-based `Input.dispatchMouseEvent` for the click. The harness's `click(x, y)` already uses CDP under the hood, which is what we need.

```python
from helpers import *
import time

# Step 1 — navigate to the settings URL with explicit business_id
DATASET_ID = "2528125054270740"  # = Meta Pixel ID
BUSINESS_ID = "2196504604213257"
goto(f"https://eventsmanager.facebook.com/events_manager2/list/dataset/{DATASET_ID}/settings?business_id={BUSINESS_ID}")
wait_for_load()
time.sleep(4)  # SPA hydration

# Step 2 — find the inner scroller. Mark it so we can re-find across re-renders.
scroller_info = js("""
const el = Array.from(document.querySelectorAll('*')).find(el => {
  const s = window.getComputedStyle(el);
  return (s.overflowY === 'auto' || s.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 50;
});
if (el) {
  el.setAttribute('data-bh-scroller', '1');
  el.scrollTop = 0;
}
el ? { sh: el.scrollHeight, ch: el.clientHeight } : null;
""")
print("inner scroller:", scroller_info)
# Expect something like { sh: 4336, ch: 638 }

# Step 3 — get center coord of the scroller (for wheel events)
center = js("""
const el = document.querySelector('[data-bh-scroller="1"]');
if (!el) return null;
const r = el.getBoundingClientRect();
({ x: Math.round(r.left + r.width / 2), y: Math.round(r.top + r.height / 2) });
""")
CX, CY = center["x"], center["y"]

# Step 4 — scroll progressively with REAL wheel events (CDP). Wait between
# steps for React to commit the render. 250 px per wheel matches how a Mac
# trackpad scrolls; smaller deltas trigger smoother virtualization.
def wheel_scroll(delta_y, steps=1):
    for _ in range(steps):
        cdp("Input.dispatchMouseEvent",
            type="mouseWheel", x=CX, y=CY,
            deltaX=0, deltaY=delta_y,
            pointerType="mouse")
        time.sleep(0.4)  # virtualization render budget

# Step 5 — scroll until target is in view + clickable
def find_target():
    return js("""
    const el = Array.from(document.querySelectorAll('button, a, [role="button"], div'))
      .find(e => /Generate\\s*access\\s*token/i.test((e.textContent || '').trim()) && e.offsetWidth > 0);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    ({ x: Math.round(r.left + r.width/2), y: Math.round(r.top + r.height/2),
       in_view: r.top > 80 && r.bottom < 750 });
    """)

for step in range(20):
    wheel_scroll(300, steps=1)
    t = find_target()
    if t and t["in_view"]:
        print(f"step {step}: target at ({t['x']}, {t['y']})")
        click(t["x"], t["y"])  # CDP-based click — survives React's trusted-event check
        time.sleep(3)
        break
else:
    raise RuntimeError("Target never came into view — Meta may have changed the layout")
```

## Why each step matters

- **Marking the scroller** (`data-bh-scroller`) — Meta's React tree re-renders aggressively, dropping our previous JS handle to the scroller element. The attribute survives re-renders.
- **Wheel events vs `scrollTop=N`** — `scrollTop` jumps content but doesn't always trigger React's virtualization commit. Wheel events emit the full event chain (`wheel` → `scroll` → React commit) that the framework expects.
- **`time.sleep(0.4)` between wheel events** — React is virtualizing in a passive listener and needs a render tick to commit. Without this, the next wheel hits stale layout and the target stays absent from DOM.
- **`click(x, y)` not `el.click()`** — `el.click()` in Meta's React tree often fails because the handler checks `event.isTrusted`. The harness's `click()` goes through CDP `Input.dispatchMouseEvent` which produces a trusted event.

## Generalization

This pattern applies to any React-virtualized inner scroll container. Other sites where it's relevant:
- Meta Business Suite (this skill)
- Google Search Console performance reports
- Stripe Dashboard's customer/balance lists (sometimes)
- Notion's database scroll inside a page
- Linear's issue list

If a site has `window.scrollTo()` working, you don't need this pattern. Probe with:

```javascript
const before = window.scrollY;
window.scrollTo(0, 1000);
const after = window.scrollY;
({ window_scrolls: before !== after });
```

If `window_scrolls: false`, you have an inner scroller — apply this pattern.
