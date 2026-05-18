# Google Ads — Audience manager and combined segments

The Audience manager surface in Google Ads is a Material/Angular app and needs
the helpers in `interaction-skills/material-ui.md` for any text entry or
checkbox interaction. Read that first.

## URLs

```
Audience manager (data segments):
https://ads.google.com/aw/audiences/management?ocid=<accountId>&euid=<euid>&authuser=0

Combined segments tab (same page, different tab):
https://ads.google.com/aw/audiences/management/compositeaudience?ocid=<accountId>&...
```

`ocid`, `euid`, `__u`, `uscid`, `__c` are all account-scoped and stable per
account. Easiest path: after you've selected an account once, save the URL —
direct navigation to that URL keeps you scoped to the same account on
subsequent runs.

## Account picker

If you start at `https://ads.google.com/aw/...` without a saved URL, Google
will redirect to `nav/selectaccount`. The list shows account IDs like
`613-261-2995` (operational) and `734-344-8194 (Manager)` (MCC roots). Click
on the `<SPAN>` containing the exact account ID — Material's parent row
elements are oversized and will land you on the wrong account if you click the
row instead of the inner ID span.

```python
js("""
const span = [...document.querySelectorAll('span')].find(s => s.textContent.trim() === '613-261-2995');
const r = span.getBoundingClientRect();
""")
# then material_click(span_x, span_y)
```

## Creating a remarketing list (Website visitors)

1. Navigate to Audience manager.
2. Find the **Create remarketing list** FAB. Its aria-label is exactly
   `"Create remarketing list"` (not "Add" — there's a separate "Add filter"
   button nearby with aria-label `"Add"` that opens a filter row, not the
   audience builder).
3. Click that FAB. On the current Google Ads UI this routes directly into the
   Website-visitors builder; you don't need to pick a sub-type.
4. Inputs on the builder page:
   - Segment name (large text input, near top)
   - URL filter input under "Refine action" (appears after clicking the
     "Refine action" link in the Actions card)
   - Days input (defaults to 30, usually leave it)
5. Fill name with `material_type(name_x, name_y, "Hale_purchasers_30d")`.
6. Click "Refine action" — `material_click` works fine on the link.
7. Fill URL field with `material_type(url_x, url_y, "/checkout/success")`.
8. Scroll the "Create segment" button into view (`material-button`, label text
   `"Create segment"`), then `material_click` it.

The audience saves and you bounce back to the list. New audience appears with
status "Populating" — Google Ads takes 24–48h to fully build it from live tag
firings.

## Creating a combined audience (Combined segments tab)

1. Click the **Combined segments** tab on the audience manager page (look for
   `<TAB-BUTTON>` with text "Combined segments").
2. Click the `<material-fab>` with aria-label `"Add"` (NOT "Create" — that's
   the global sidebar FAB).
3. A small popover appears with a `"Combined segment"` option. The popover is
   transient and any JS query dismisses it — click the option directly at its
   approximate coords without an intervening query.
4. Modal dialog opens with title "New combined audience segment". Inputs:
   - Segment name field
   - "Add segments (OR)" search field — the Include slot
   - "Narrow your segment (AND)" link
   - "Exclude segments (NOT)" link — clicking this swaps the lower panel
     between the Include / AND / Exclude search slots
5. Fill name via `material_type`.
6. `material_type` into the OR search field with your audience name (e.g.
   `"hale_all_visitors_30d"`). Results render in a dropdown after ~1.5s.
7. Find the result row's `<material-checkbox>` and `material_click` it. The
   checkbox center is what you want — JS `.click()` on the underlying input
   toggles state but doesn't update aria-checked or the chip. See
   `interaction-skills/material-ui.md` for the reason.
8. Click "Exclude segments (NOT)" link. The lower panel swaps. `material_type`
   the second audience name, then `material_click` its checkbox.
9. Find the "Create" button at the bottom of the modal — there's also a
   "Cancel" right next to it, target by exact text match `=== "Create"`.
10. `material_click` Create. Modal closes and the combined audience appears in
    the Combined segments list.

Total time end-to-end: ~30 seconds if everything goes right, several minutes
if you're racing focus with another browser-harness session (see the
multi-agent gotcha in `SKILL.md`).

## Limits of URL-based filtering

Google Ads' Refine action panel only supports URL contains / starts with /
equals / regex. There's no direct conversion-event filter in this builder. So
"started checkout but didn't purchase" can't be expressed as a single
audience. The 2-step pattern is:

- Build `Hale_all_visitors_30d` (URL contains `thehale.ca`)
- Build `Hale_purchasers_30d` (URL contains `/checkout/success`)
- Combined segment: include #1, exclude #2

This is the same definition real-people-who-meant-to-buy uses, just expressed
as set difference on the visitor sets.

If you need true conversion-event filtering, link a GA4 property to the
Google Ads account and build the audience in GA4 — those audiences sync over
and can use any GA4 event with any parameter.

## Account-scoping warning

Hale Health's ads currently run inside the **CrewNest** Google Ads account
(`613-261-2995`) to burn down promo credits. Audiences created in this
account ARE the right place for Hale remarketing, even though the account
name doesn't say Hale. See `feedback-hale-runs-on-crewnest-google-ads.md` in
the user's vault for the why.

Conversion actions, audiences, and historical reporting for Hale all live in
CrewNest's account. If you create them somewhere else they won't link up.
