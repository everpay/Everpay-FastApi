# VGS token intake and durable payment-intent lifecycle

This release adds a narrow, secure boundary around the existing OS VGS Collect pattern. It does **not** enable processor dispatch or claim that a payment has been authorized, captured, or settled.

## Card-data boundary

1. The browser collects card number, expiry and CVC inside VGS Collect fields.
2. VGS Collect submits those fields directly to the configured VGS vault (`/post`).
3. The browser sends only the opaque `vgs_alias` to `POST /api/v1/payment-methods/tokenized`.
4. FastAPI stores the alias and merchant/customer references in CockroachDB. It never accepts PAN, expiry, or CVC.
5. Card payment intents must reference an active vaulted payment method owned by the same merchant.

The VGS vault ID/environment are public Collect configuration in the browser. VGS credentials must never be exposed to the browser or committed. Configure VGS Collect domain/origin restrictions in the VGS dashboard. Do not route an alias to a card processor until that processor's VGS outbound route, destination allow-list, field mappings, and PCI scope have been reviewed and tested.

## Example environment values

The root `.env.example` includes these documentation placeholders:

- `VGS_COLLECT_VAULT_ID` — public vault identifier used by the browser Collect integration.
- `VGS_COLLECT_ENVIRONMENT` — VGS Collect environment, initially `sandbox`.
- `VGS_COLLECT_SUBDOMAIN` — the vault's configured VGS subdomain.
- `VGS_COLLECT_ALLOWED_ORIGIN` — the frontend origin to allow in the VGS dashboard.

These are **frontend configuration placeholders**, not FastAPI server settings; the current FastAPI `Settings` class does not consume them. Put them in the frontend's environment configuration when wiring VGS Collect, and expose only the public values required by the browser. Keep VGS API credentials, private keys, and all provider secrets in the deployment secret manager. Do not copy a backend `.env` file into a frontend bundle.

VGS outbound routes are configured and controlled in the VGS dashboard. No outbound route ID, destination, or processor field mapping has been assumed in this repository because those details have not yet been supplied and verified.

## Endpoints

- `POST /api/v1/payment-methods/tokenized` — persist a VGS alias after browser-side tokenization. Requires a valid Supabase user token and merchant ownership.
- `POST /api/v1/payment-intents` — create a durable `created` intent. Requires `Idempotency-Key`; replay with the same key and same request returns the existing intent; reuse with different request data returns `409`.
- `GET /api/v1/payment-intents/{intent_id}?merchant_id=...` — retrieve an intent after merchant ownership validation.

Payment-intent creation does not call a processor. Response includes `execution: not_dispatched`. No endpoint in this release changes an intent to succeeded or posts a ledger entry.

## Database migration

Run `migrations/0002_secure_payment_lifecycle.sql` as a separately reviewed CockroachDB migration. The application does not auto-create tables. It creates `fastapi_vaulted_payment_methods` and `fastapi_payment_intents`, with merchant-scoped alias uniqueness and merchant-scoped idempotency uniqueness.

The migration intentionally does not create balances, ledger accounts, captures, refunds, payouts, or settlement tables. Those require the approved system-of-record schema and accounting invariants.

## Next enablement gates

- Confirm the deployed VGS vault ID/environment and approved Collect origins.
- Configure and test VGS outbound proxy routes for each card processor. The source OS payment function currently builds direct card requests using PAN/CVC; this FastAPI port does not reproduce that raw-card path.
- Map provider-specific authorization, 3DS continuation, status lookup, void/capture, refund, and webhook signatures.
- Add durable provider-event inbox/outbox, event replay protection, reconciliation and ledger posting against the approved CockroachDB schema.
- Run sandbox contract tests and security review before enabling dispatch.
