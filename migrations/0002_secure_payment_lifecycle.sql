-- CockroachDB migration: VGS-alias storage and durable, idempotent payment intents.
-- Run as a separately reviewed migration job. This service never stores PAN or CVV.

CREATE TABLE IF NOT EXISTS fastapi_vaulted_payment_methods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id UUID NOT NULL,
    customer_reference STRING NOT NULL,
    vgs_alias STRING NOT NULL,
    status STRING NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_vaulted_method_alias UNIQUE (merchant_id, customer_reference, vgs_alias)
);

CREATE INDEX IF NOT EXISTS idx_vaulted_methods_merchant_customer
    ON fastapi_vaulted_payment_methods (merchant_id, customer_reference, status);

CREATE TABLE IF NOT EXISTS fastapi_payment_intents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merchant_id UUID NOT NULL,
    amount DECIMAL(20, 6) NOT NULL CHECK (amount > 0),
    currency STRING(3) NOT NULL,
    payment_method STRING NOT NULL,
    payment_method_id UUID NULL REFERENCES fastapi_vaulted_payment_methods(id),
    customer_reference STRING NULL,
    idempotency_key STRING NOT NULL,
    request_fingerprint STRING(64) NOT NULL,
    status STRING NOT NULL DEFAULT 'created'
        CHECK (status IN ('created', 'pending', 'requires_action', 'succeeded', 'failed', 'canceled', 'unknown')),
    processor STRING NULL,
    provider_reference STRING NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_payment_intent_idempotency UNIQUE (merchant_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_fastapi_payment_intents_merchant_created
    ON fastapi_payment_intents (merchant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_fastapi_payment_intents_provider_reference
    ON fastapi_payment_intents (processor, provider_reference) WHERE provider_reference IS NOT NULL;
