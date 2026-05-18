# Material / Polymer / Angular text inputs and checkboxes

Some Google-owned UIs (Google Ads, GA4 admin, Workspace admin, older Firebase
console) and many Angular Material 3 / Polymer apps refuse to register
events from a default `click()` — even though that same `click()` works fine on
plain `<input>` and on most React/Tailwind apps.

Symptoms:

- `click(x, y)` lands on a `<material-checkbox>` but `aria-checked` doesn't flip.
- `click(x, y)` followed by `type_text(...)` does nothing — the focus never
  commits and the keystrokes go to `<body>`.
- A JS native value-setter on the underlying `<input>` sets `.value` but the
  visible field renders empty (React/Angular controlled-input lifecycle
  overwrites it on the next render).
- A phantom hidden `<input>` at `(0, 0)` keeps the old value while the visible
  input is empty.

## Use these helpers

```python
material_click(x, y)              # checkboxes, FAB buttons, dropdowns
material_type(x, y, "text")       # text fields, search boxes, autocompletes
```

Both are pre-imported. They live in `helpers.py`.

The trick is timing:

- `material_click` inserts **a 50ms gap between `mousePressed` and `mouseReleased`**.
  Material's pointerdown handler reads pointerup latency to decide whether the
  event is a real click; a zero-gap press+release looks like a phantom event and
  gets dropped.
- `material_type` does `material_click` → **400ms settle** → `Input.insertText`.
  The settle is the window Angular/React needs to commit focus and bind the
  controlled-input state. Skip it and the insertText fires before focus is
  ready and the characters land in `<body>`.

## When to reach for these

Google Ads anything (audiences, conversions, campaigns), GA4 admin, Firebase
console legacy, anything that uses `<material-input>`, `<material-checkbox>`,
`<material-fab>`, `<material-list-item>`, `<material-button>` tags. If you see
those tags in DOM inspection, default to `material_click` / `material_type` for
the rest of the session.

## Don't bother

- React/Next.js apps with `<input>`: regular `click()` + `type_text()` works.
- Headless Chromium scraping where the daemon owns its own profile: `click()`
  works because there's no other client racing with focus.
- Anything where you can hit an XHR/JSON endpoint instead. Per the harness
  README, browser automation against Google Ads is slow and brittle. Reach for
  the Google Ads API if the same task will be repeated more than twice.

## Why `js(...el.click())` isn't a substitute

Direct DOM `.click()` on a `<material-checkbox>` calls the underlying `<input>`'s
click handler, but Material registers behavior on `pointerdown` / `pointerup`
synthetic events, not on the native click. The DOM click() fires synthetic
events that bypass Material's gesture detector. Result: the input toggles
internally but the Angular state, the aria-checked attribute, and the rendered
chip do not update.

The CDP `Input.dispatchMouseEvent` path goes through the browser's compositor
just like a real human click would, which is what Material expects.

## Edge cases

- **Hidden phantom inputs.** Google Ads' Material text fields often have a
  hidden `<input>` at `(0, 0)` mirroring state for the visible field. Don't
  target it. Filter inputs by `getBoundingClientRect().width > 0` when finding
  the right one.
- **Floating labels capturing clicks.** Some Material inputs have a label that
  intercepts clicks until the input is focused. `material_click` at the visible
  input's center still works — the compositor click hits the topmost listener
  for that pixel, and Material's input wrapper forwards it to the inner
  `<input>` regardless of which child element drew there visually.
- **Multi-step modals (combined audience builder).** After clicking a result
  row in a search dropdown, give it 1.5s before screenshotting — Material's
  ripple animation and chip-render commit have a non-trivial delay.
