# chatgpt.com — sending prompts

## The gotcha

ChatGPT's composer is a ProseMirror contenteditable, NOT a plain textarea. Two
implications:

1. `editor.value = "..."` does nothing. You need `document.execCommand('insertText', ...)` after `editor.focus()`.
2. **`button.click()` on the send button silently no-ops** — ChatGPT's React
   handler is hooked to KEYBOARD events on the editor, not to synthetic
   `MouseEvent`s on the button. The button enables visually but clicking it
   programmatically doesn't trigger the send.

## What works

```js
// Inject the prompt
const editor = document.querySelector('#prompt-textarea')
  || document.querySelector('[contenteditable="true"]');
editor.focus();
editor.innerHTML = '';
document.execCommand('insertText', false, promptString);

// Send via Enter key dispatch on the editor
const ev = new KeyboardEvent('keydown', {
  key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
  bubbles: true, cancelable: true,
});
editor.dispatchEvent(ev);
```

## What DOESN'T work

- `sendBtn.click()` — button enables visually but doesn't fire send
- `sendBtn.dispatchEvent(new MouseEvent('click', ...))` — same
- Setting `editor.textContent = "..."` — React state doesn't pick it up
- Setting `editor.innerText = "..."` — same

## File upload via DOM.setFileInputFiles

Standard pattern, no ChatGPT-specific quirks:

```python
doc = cdp("DOM.getDocument", session_id=sid, depth=-1)
root = doc["root"]["nodeId"]
r = cdp("DOM.querySelector", session_id=sid, nodeId=root, selector="input[type='file']")
cdp("DOM.setFileInputFiles", session_id=sid, files=[path], nodeId=r["nodeId"])
# Wait ~1.5s for preview to render before sending the prompt
```

Multiple file inputs exist on the page (composer, settings, etc.). The first
match is the composer input — the one that attaches to the next message.

## Multi-tab parallel pattern

To generate N images in parallel:

1. Open N tabs via `new_tab("https://chatgpt.com/")` (sequential, fast)
2. For each new tab: `attach_tab(target_id, make_current=False)` to get a session_id
3. Per tab: upload file, inject prompt, dispatch Enter
4. Per tab in parallel via ThreadPoolExecutor: poll for `main img` count to
   increase, then `fetch()` the latest generated image's `src`, return as
   base64 via `btoa(binary_string)`, write to disk

Total time = max single-image gen time (~60-90s for GPT Image 2) + setup overhead.
8 images in parallel ~= 2-3 minutes vs ~10 minutes serial.

## Image download

The generated image is an `<img>` with `alt` matching `/Generated/i`. Its `src`
URL has auth tokens in query params — can't hand the URL out, but page-context
`fetch()` works because cookies are present:

```js
(async () => {
  const imgs = document.querySelectorAll('main img');
  const gen = Array.from(imgs).filter(i => /generated/i.test(i.alt));
  const latest = gen[gen.length - 1];
  const res = await fetch(latest.src);
  const buf = await res.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return {b64: btoa(bin), bytes: bytes.length};
})()
```

Decode base64 server-side, write to disk.

## Field-tested 2026-05-19

- 10-slide Ihya comic strip generated in parallel via this pattern
- Discovered button.click() no-op the hard way after the original send code
  appeared to work (prompts injected, click returned true) but no message was
  actually sent server-side
- Manual Enter dispatch via JS unblocked all 8 tabs simultaneously

## Rate limits (ChatGPT Pro)

Image generation has a rolling rate limit of roughly **40 images per 3 hours**
on ChatGPT Pro (as of 2026-05). Hitting the cap returns either a queued/delayed
generation OR a visible error in the chat. Pattern to handle:

1. Track successful gens per session — pause / kill the batch if approaching ~35.
2. If a batch fails mid-flight with rate-limit signals (`Too many` / `rate limit`
   visible in `document.body.innerText`), DO NOT auto-close pending tabs —
   leave them open so the user can retry manually after the reset window.
3. Resume time: ~2-3 hours from first hit (rolling window). Set a reminder.

The `close_tabs_by_url("chatgpt.com/c/")` cleanup pattern is correct after a
SUCCESSFUL batch but should NOT fire during a rate-limit-failure path.

## MANDATORY: Pass canonical product refs when prompt mentions product

The most common quality regression on brand image gen is this one: a prompt
mentions a product (sachet, pouch, can, jar, label) but no reference image
gets uploaded — so the model FABRICATES a version of the product. The output
looks superficially close to the brand but the fabricated product DRIFTS from
the canonical design — wrong typography, invented mineral lists, made-up
ornamental flourishes, wrong layout slots.

Visible signs the model is fabricating product details:
- Decorative ornamental motifs you've never seen on your real packaging
- Mineral / nutritional callouts in different positions or with different content
- Subtitle text the brand never wrote ("NO ARTIFICIAL SWEETENERS", invented tagline)
- Typography position shifted from canonical layout
- Weight / size callouts that don't match brand SKU spec
- Gold rules / dividers in different positions or missing

**RULE (non-negotiable):** if your prompt body mentions the product, the
canonical product reference image MUST be uploaded as a CDP file input
BEFORE the prompt is injected.

```python
def upload_ref(sid, ref_path):
    doc = cdp("DOM.getDocument", session_id=sid, depth=-1)
    root = doc["root"]["nodeId"]
    r = cdp("DOM.querySelector", session_id=sid, nodeId=root, selector="input[type='file']")
    cdp("DOM.setFileInputFiles", session_id=sid, files=[ref_path], nodeId=r["nodeId"])
    time.sleep(1.5)  # let preview render before sending prompt
```

For brands with multiple SKU variants (different colors, flavors), pass the
SKU-specific reference, not just a generic product photo. E.g., a quote tile
featuring a Pomegranate Mint sachet should reference the Pomegranate Mint
sachet asset, not the Mango Honey one.

When a single asset shows multiple SKUs (e.g., variety pack pouch with all 4
flavors visible), pass the variety pouch + ONE sachet as two refs — model
uses both to lock the SKU family.

**Field-tested 2026-05-19 (regression caught after the fact):** generated 5
Ihya brand-artifact assets in parallel without product refs. All 5 came back
with fabricated sachet/pouch designs — invented mineral lists, decorative
gold flourishes, repositioned typography. Had to flag + plan to regenerate.
Lesson codified here so next agent's first parallel batch doesn't repeat it.
