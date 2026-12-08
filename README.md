# Everpay FastAPI

FastAPI backend for Everpay Platform OS. It runs alongside the existing React/Vite frontend and Supabase functions; it does not replace either application.

## Architecture

- **Supabase Auth** validates user access tokens; Supabase continues to own authentication and user/profile/application data.
- **CockroachDB** is the financial system of record. The payment-intent and VGS-alias tables are added through a separate, reviewed migration; the app does not create schema at startup.
- **Celery + Redis** provide background task execution. Celery Beat is configured but financial/outbox schedules are intentionally absent until the approved schema and operational contract are available.
- **VGS** remains the tokenization boundary. Do not send or persist raw PAN/CVV through this API.
- **DigitalOcean** is staging; **AWS** is production. Deployments and secrets are managed outside this repository.

## Endpoints

| Endpoint | Purpose |
|---|---|
| GET / | Service identity |
| GET /health/live | Process liveness |
| GET /health/ready | CockroachDB/Redis readiness |
| GET /v1/me | Validated Supabase identity |
| POST /v1/compliance/didit/sdk-token | Authenticated, transaction-bound Didit device token |
| GET /v1/compliance/didit/transactions/{transaction_id} | Owner-scoped current screening status |
| POST /v1/compliance/didit/webhook | Didit signed webhook receiver (hidden from public OpenAPI) |

Interactive docs are available at /docs outside production and disabled in production.

## Provider adapter port

The first direct hosted-payment adapters from the supplied Everpay OS archive are implemented in `app/providers/adapters`: Bounce, Cregis, Tylt Open Banking, Paygate10, MakaPay and SmartFastPay. The port preserves provider-specific request shapes, signing, idempotency headers and redirect/pending semantics where the source archive documents them. Missing credentials fail closed; the OS's local simulation paths are not carried over.

See [docs/PROVIDER_ADAPTER_PORT.md](docs/PROVIDER_ADAPTER_PORT.md) for the source-to-port map and providers that remain disabled. Providers whose OS implementation delegates to Supabase Edge Functions are not silently called from FastAPI.

## VGS and payment lifecycle

Card details must be collected by VGS Collect in the browser and tokenized directly to the VGS vault. FastAPI accepts only the opaque alias. Apply [migrations/0002_secure_payment_lifecycle.sql](migrations/0002_secure_payment_lifecycle.sql) manually after review. Card payment intents must reference an active vaulted method owned by the same merchant.

**Payment execution is still disabled.** Creating an intent persists status `created` and returns `execution: not_dispatched`; it does not call a processor. No charge, refund, payout, ledger posting, settlement, or webhook route is enabled. See [docs/VGS_PAYMENT_LIFECYCLE.md](docs/VGS_PAYMENT_LIFECYCLE.md) for required VGS outbound routes and remaining enablement gates.

## Run locally

1. Create a Python 3.12 environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and set Supabase URL/key, CockroachDB URL, Redis URL, exact CORS origins and sandbox provider credentials as needed.
4. Start the API with `uvicorn app.main:app --reload --port 8000`.
5. Start a worker in a separate process with `celery -A app.worker.celery_app worker --loglevel=INFO`.
6. Start the scheduler only when approved periodic tasks have been added with `celery -A app.worker.celery_app beat --loglevel=INFO`.

The legacy `main:app` import remains supported for deployments that still use the original module path.
## Didit transaction monitoring

See docs/DIDIT_TRANSACTION_MONITORING.md for the server lane, device lane, webhook verification, CockroachDB migration, and decision-handling requirements. Apply migrations/20261124_001_didit_transaction_monitoring.sql before enabling the integration. Set DIDIT_API_KEY and DIDIT_WEBHOOK_SECRET only in the backend environment or secret manager. Local development keeps common application settings in ignored .env and Didit credentials in ignored .env.local.

The server lane is a backend service method, not a public client endpoint. Call it only after the payment/ledger/payout service has loaded and validated the source transaction. Device SDK tokens are minted only for a pre-registered transaction belonging to the authenticated user.

## Run locally

Build with `docker build -t everpay-api .` and run with required environment variables supplied by your secret manager/orchestrator. The image runs as a non-root user and has a liveness health check.

## Tests

Run `pytest -q`. Database migration and provider sandbox tests must be run in the relevant deployment environment before enabling payment dispatch.
1. Use Python 3.12 and install dependencies with pip install -r requirements.txt.
2. Copy .env.example to .env for common application settings. Keep DIDIT_API_KEY and DIDIT_WEBHOOK_SECRET in .env.local (the Didit settings loader reads both files). Never commit either file.
3. Apply the approved CockroachDB migrations in order.
4. Start the API with uvicorn app.main:app --reload --port 8000.
5. Start a worker in a separate process with celery -A app.worker.celery_app worker --loglevel=INFO.

## Tests

Run pytest -q.

## Financial route boundary

Existing Platform OS contracts include charge, refund, payout, merchant summary, treasury liquidity, rate limits and adaptive rate limits. This repository does not fake success for those operations. Durable financial endpoints require the current approved CockroachDB schema, Supabase merchant authorization model, provider contracts, idempotency, reconciliation and webhook semantics. See docs/IMPLEMENTATION_BOUNDARIES.md.
