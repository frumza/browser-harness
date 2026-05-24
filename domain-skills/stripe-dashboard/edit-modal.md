# Stripe Dashboard — business_profile edits (TOS URL, privacy URL, support info)

`dashboard.stripe.com/settings/business-details` is a React SPA whose modals are genuinely hostile to headless drivers. **Use the API instead. One HTTP call replaces the entire dashboard dance.**

## Do this first

**Skip the dashboard.** `POST /v1/account` with a **live** secret key updates `business_profile.*` directly.

```bash
# Set TOS + privacy URLs (the two fields needed to enable
# consent_collection.terms_of_service on Checkout Sessions).
curl -X POST https://api.stripe.com/v1/account \
  -u "sk_live_xxx:" \
  -d "business_profile[terms_of_service_url]=https://example.com/terms" \
  -d "business_profile[privacy_policy_url]=https://example.com/privacy"

# Customer-facing support info (email, phone, URL).
curl -X POST https://api.stripe.com/v1/account \
  -u "sk_live_xxx:" \
  -d "business_profile[support_email]=hello@example.com" \
  -d "business_profile[support_phone]=+1-555-555-5555" \
  -d "business_profile[support_url]=https://example.com/support"
```

Verify:

```bash
curl -sS https://api.stripe.com/v1/account -u "sk_live_xxx:" \
  | jq '.business_profile | {terms_of_service_url, privacy_policy_url, support_email}'
```

## Critical: requires the LIVE key

`/v1/account` rejects test keys with `Only live keys can access this method`. Test-mode dashboards expose the same UI form but it's persisted to a separate test account record; for the **live** account profile you MUST use the live secret key. There's no other path.

If you don't have the live key handy, the user does — surface a one-liner curl for them to run rather than trying the dashboard.

## Why not the dashboard

The Business details modal (Settings → Business → Public details → Customer support information) has every classic React-SPA anti-bot trait:

1. **No labeled save button inside the modal.** No `<button>` element matches `Save`/`Update`/`Submit`/`Continue` text inside `[role=dialog]`. Stripe renders the footer button outside the dialog root via React portal, OR uses a hidden form-submit affordance, OR auto-saves on blur. None of those are reachable via the usual `material_click("Save")` pattern.
2. **Modal silently closes on programmatic interaction.** Any synthetic `mousedown` / `focusout` on the wrong target triggers a cleanup handler that dismisses the modal — and Stripe doesn't toast an error, the URLs you typed just vanish.
3. **Field-fill works fine via setter pattern.** `Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, url)` then `dispatchEvent('input')` / `dispatchEvent('change')` lands the value in React state cleanly. The problem is exclusively **committing** the change, not entering it.
4. **The `Edit` button inside `[role=dialog]` is the WRONG one.** There are two `Edit` buttons on `/settings/business-details`: one opens "Edit business details" (industry / website / product description), the other opens "Edit customer support information" (the TOS/privacy/support fields). Use `find_row_action("Customer support information", "Edit")` to disambiguate.

Total time burned trying to drive it: ~45 min. Total time via API once you have the live key: ~5 sec.

## When the dashboard is actually unavoidable

Only one case: you're enabling a Stripe **dashboard-only** feature (e.g., Connect onboarding flow, Tax registration onboarding wizard) that has no API equivalent. For everything in `business_profile.*`, `settings.*`, `branding.*`, `payouts.*` — use the API.

## Related: enabling Checkout `consent_collection.terms_of_service`

The reason you'd touch this in the first place. Checkout Sessions silently 400 with the message:

> "You cannot collect consent to your terms of service unless a URL is set in the Stripe Dashboard"

…unless `business_profile.terms_of_service_url` is set on the account. Once the curl above lands, the following works:

```ts
stripe.checkout.sessions.create({
  // ...
  consent_collection: { terms_of_service: 'required' },
});
```

## Codification context

Codified 2026-05-22 during the Dastaan Stories production-hardening pass. The earlier `cloudflare/turnstile.md` doc captured the same lesson for a different SaaS — Stripe and Cloudflare dashboards share enough React-SPA-anti-bot DNA that the pattern is now: **before driving any payments / infra SaaS dashboard headlessly, check if a public API field matches what you're trying to set. It almost always does.**

## See also

- `cloudflare/turnstile.md` — same pattern, different SaaS
- [Stripe API: Account](https://stripe.com/docs/api/accounts/update) — full list of `business_profile.*` fields settable via `/v1/account`
