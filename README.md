# Everpay FastAPI

FastAPI backend foundation for Everpay Platform OS. This service is designed to run alongside the existing React/Vite frontend and Supabase functions; it does not replace either application.

## Architecture boundary

- **Supabase Auth** validates user access tokens; Supabase continues to own authentication and user/profile/application data.
- **CockroachDB** is the financial system of record. This branch adds connectivity and readiness checks only; it does not invent ledger tables or run schema migrations.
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

Interactive docs are available at /docs outside production. They are disabled when APP_ENV=production.

## Provider adapter port

The first direct hosted-payment adapters from the supplied Everpay OS archive are implemented in `app/providers/adapters`: Bounce, Cregis, Tylt Open Banking, Paygate10, MakaPay and SmartFastPay. The port preserves provider-specific request shapes, signing, idempotency headers and redirect/pending semantics where the source archive documents them. Missing credentials fail closed; the OS's local simulation paths are not carried over.

See [docs/PROVIDER_ADAPTER_PORT.md](docs/PROVIDER_ADAPTER_PORT.md) for the source-to-port map and the providers that remain disabled. Card processors require a VGS-backed PCI vault integration; raw PAN/CVV are deliberately not accepted. Providers whose OS implementation delegates to Supabase Edge Functions are not silently called from FastAPI.

**This is not yet a payment execution API.** No charge, refund, payout, ledger posting, settlement or webhook route is enabled by this adapter port. Payment execution remains blocked until the approved CockroachDB schema, merchant authorization, durable idempotency, outbox/reconciliation and webhook contracts are integrated and tested.

## Run locally

1. Create a Python 3.12 environment.
2. Install dependencies with `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env  and set Supabase URL/key, CockroachDB URL, Redis URL, exact CORS origins and sandbox provider credentials as needed.
4. Start the API with `uvicorn app.main:app --reload --port 8000`.
5. Start a worker in a separate process with `celery -A app.worker.celery_app worker --loglevel=INFO`.
6. Start the scheduler only when approved periodic tasks have been added with `celery -A app.worker.celery_app beat --loglevel=INFO`.

The legacy `main:app` import remains supported for deployments that still use the original module path.

## Container

Build with `docker build -t everpay-api .` and run with required environment variables supplied by your secret manager/orchestrator. The image runs as a non-root user and has a liveness health check.

## Tests

Run `pytest -q`.

No database tables are created automatically. No raw card data is stored. No provider credentials belong in source control.
