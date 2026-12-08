# Everpay FastAPI

FastAPI backend foundation for Everpay Platform OS. This service is designed to run alongside the existing React/Vite frontend and Supabase functions; it does not replace either application.

## Architecture boundary

- **Supabase Auth** validates user access tokens; Supabase continues to own authentication and user/profile/application data.
- **CockroachDB** is the financial system of record. The payment-intent and VGS-alias tables are added through a separate, reviewed migration; the app does not create schema at startup.
- **Celery + Redis** provide background task execution. Celery Beat is configured but financial/outbox schedules are intentionally absent until the approved schema and operational contract are available.
- **VGS** remains the tokenization boundary. Do not send or persist raw PAN/CVV through this API.
- **DigitalOcean** is staging; **AWS** is production. Deployments and secrets are managed outside this repository.

## Implemented endpoints

| Endpoint | Purpose |
|---|---|
| GET / | Service identity |
| GET /health/live | Process liveness |
| GET /health/ready | CockroachDB/Redis readiness when configured |
| GET /api/v1/me | Validated Supabase identity (Bearer token required) |
| GET /api/v1/providers | Authenticated read-only provider adapter coverage catalog |
| POST /api/v1/payment-methods/tokenized | Store browser-tokenized VGS alias for an owned merchant |
| POST /api/v1/payment-intents | Create a durable, merchant-scoped idempotent payment intent |
| GET /api/v1/payment-intents/{id} | Retrieve an owned merchant payment intent |

Interactive docs are available at /docs outside production. They are disabled when APP_ENV=production.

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

## Container

Build with `docker build -t everpay-api .` and run with required environment variables supplied by your secret manager/orchestrator. The image runs as a non-root user and has a liveness health check.

## Tests

Run `pytest -q`. Database migration and provider sandbox tests must be run in the relevant deployment environment before enabling payment dispatch.

No database tables are created automatically. No raw card data is stored. No provider credentials belong in source control.
