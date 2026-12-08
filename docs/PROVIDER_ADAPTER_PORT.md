# Everpay OS provider adapter port (FastAPI)

This is a provider integration layer, not a payment API or ledger implementation. The port is based on the supplied `everpay-platform-os-staging` archive.

## Direct hosted adapters
| Provider | OS source | Port |
|---|---|---|
| Bounce | `process-payment`, `_shared/bounce.ts` | Ed25519 request signing, idempotency, redirect host validation, HMAC webhook verification. Browser return is not proof of payment. |
| Cregis | `process-payment`, `_shared/cregis.ts` | Canonical MD5 signing and `/api/v2/checkout`; HTTPS callback required. |
| Tylt Open Banking | `process-payment`, `_shared/tylt-openbanking-payin-client.ts` | EUR/GBP, HMAC-SHA256 exact-body signature, hosted bank-page host validation. |
| Paygate10 | `process-payment` | JazzCash/EasyPaisa hosted initiation. |
| MakaPay | `process-payment` | Active method discovery then hosted initiation. Preserves OS whole-major-unit rounding; confirm amount semantics before activation. |
| SmartFastPay | `process-payment` | PIX only. Simulation removed; verified customer document and HTTPS webhook required. |

## Not executable yet
Card rails (ShieldHub, BrokerPay, Circoflows, PixelPay, Plgin, Asteria, Mondo) need a VGS-backed token/vault integration and PCI boundary. No PAN/CVV is accepted here. Matrix, Pacopay, Prometeo, DCBank and other delegated paths call separate Supabase Edge Functions in the OS; they remain disabled until their dependencies are ported directly. No service-role Edge Function proxy is added.

## Activation boundary
- No charge/refund/payout/ledger/webhook endpoint is enabled.
- Missing credentials fail closed; no simulation path is copied.
- Payment commands require merchant ID, order ID, positive Decimal amount and idempotency key.
- Provider responses are not settlement. Reconcile verified webhooks/status API before ledger posting.
- Secrets belong in deployment secret management, never source control.

See `.env.example` for environment names. Provider sandbox E2E and webhook delivery tests are still required before live activation.
