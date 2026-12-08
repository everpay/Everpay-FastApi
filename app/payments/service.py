from __future__ import annotations
import hashlib, json
from decimal import Decimal
from uuid import UUID
from sqlalchemy import text
from fastapi import HTTPException
from app.core.db import get_engine

def request_fingerprint(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()

async def save_vgs_alias(*, merchant_id: str, customer_reference: str, alias: str) -> dict:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="Payment database is not configured")
    async with engine.begin() as conn:
        row = (await conn.execute(text("""
            INSERT INTO fastapi_vaulted_payment_methods (merchant_id, customer_reference, vgs_alias, status)
            VALUES (:merchant_id, :customer_reference, :vgs_alias, 'active')
            ON CONFLICT (merchant_id, customer_reference, vgs_alias) DO NOTHING
            RETURNING id, merchant_id, customer_reference, status, created_at
        """), {"merchant_id": merchant_id, "customer_reference": customer_reference, "vgs_alias": alias})).mappings().first()
        if row is None:
            row = (await conn.execute(text("""
                SELECT id, merchant_id, customer_reference, status, created_at
                FROM fastapi_vaulted_payment_methods
                WHERE merchant_id=:merchant_id AND customer_reference=:customer_reference AND vgs_alias=:vgs_alias
            """), {"merchant_id": merchant_id, "customer_reference": customer_reference, "vgs_alias": alias})).mappings().first()
    return dict(row)

async def create_intent(*, merchant_id: str, amount: Decimal, currency: str, payment_method: str,
                        payment_method_id: str | None, customer_reference: str | None,
                        idempotency_key: str, metadata: dict) -> tuple[dict, bool]:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="Payment database is not configured")
    if payment_method == "card" and not payment_method_id:
        raise HTTPException(status_code=422, detail="A vaulted VGS payment method is required for card payments")
    if payment_method_id:
        try: UUID(payment_method_id)
        except ValueError as exc: raise HTTPException(status_code=422, detail="Invalid payment_method_id") from exc
    payload = {"amount": str(amount), "currency": currency, "payment_method": payment_method,
               "payment_method_id": payment_method_id, "customer_reference": customer_reference,
               "metadata": metadata}
    fingerprint = request_fingerprint(payload)
    async with engine.begin() as conn:
        # Idempotent replay is resolved before mutable payment-method state is checked.
        existing = (await conn.execute(text("""
            SELECT id, merchant_id, amount, currency, payment_method, payment_method_id,
                   status, processor, provider_reference, created_at, updated_at, request_fingerprint
            FROM fastapi_payment_intents WHERE merchant_id=:merchant_id AND idempotency_key=:idempotency_key
        """), {"merchant_id": merchant_id, "idempotency_key": idempotency_key})).mappings().first()
        if existing:
            if existing["request_fingerprint"] != fingerprint:
                raise HTTPException(status_code=409, detail="Idempotency key was already used with a different request")
            result = dict(existing); result.pop("request_fingerprint", None)
            return result, False
        if payment_method_id:
            method = (await conn.execute(text("""
                SELECT id, customer_reference FROM fastapi_vaulted_payment_methods
                WHERE id=:id AND merchant_id=:merchant_id AND status='active'
            """), {"id": payment_method_id, "merchant_id": merchant_id})).first()
            if not method:
                raise HTTPException(status_code=404, detail="Active vaulted payment method not found for merchant")
            if customer_reference and method["customer_reference"] != customer_reference:
                raise HTTPException(status_code=422, detail="Payment method does not belong to the supplied customer reference")
        inserted = (await conn.execute(text("""
            INSERT INTO fastapi_payment_intents (
                merchant_id, amount, currency, payment_method, payment_method_id,
                customer_reference, idempotency_key, request_fingerprint, status, metadata
            ) VALUES (
                :merchant_id, :amount, :currency, :payment_method, :payment_method_id,
                :customer_reference, :idempotency_key, :request_fingerprint, 'created', CAST(:metadata AS JSONB)
            )
            ON CONFLICT (merchant_id, idempotency_key) DO NOTHING
            RETURNING id, merchant_id, amount, currency, payment_method, payment_method_id,
                      status, processor, provider_reference, created_at, updated_at
        """), {"merchant_id": merchant_id, "amount": amount, "currency": currency,
              "payment_method": payment_method, "payment_method_id": payment_method_id,
              "customer_reference": customer_reference, "idempotency_key": idempotency_key,
              "request_fingerprint": fingerprint, "metadata": json.dumps(metadata)})).mappings().first()
        if inserted:
            return dict(inserted), True
        existing = (await conn.execute(text("""
            SELECT id, merchant_id, amount, currency, payment_method, payment_method_id,
                   status, processor, provider_reference, created_at, updated_at, request_fingerprint
            FROM fastapi_payment_intents WHERE merchant_id=:merchant_id AND idempotency_key=:idempotency_key
        """), {"merchant_id": merchant_id, "idempotency_key": idempotency_key})).mappings().first()
        if not existing:
            raise HTTPException(status_code=409, detail="Idempotency conflict; retry with the same key")
        if existing["request_fingerprint"] != fingerprint:
            raise HTTPException(status_code=409, detail="Idempotency key was already used with a different request")
        result = dict(existing); result.pop("request_fingerprint", None)
        return result, False

async def get_intent(*, merchant_id: str, intent_id: str) -> dict:
    engine = get_engine()
    if engine is None:
        raise HTTPException(status_code=503, detail="Payment database is not configured")
    try: UUID(intent_id)
    except ValueError as exc: raise HTTPException(status_code=404, detail="Payment intent not found") from exc
    async with engine.connect() as conn:
        row = (await conn.execute(text("""
            SELECT id, merchant_id, amount, currency, payment_method, payment_method_id,
                   status, processor, provider_reference, created_at, updated_at
            FROM fastapi_payment_intents WHERE id=:id AND merchant_id=:merchant_id
        """), {"id": intent_id, "merchant_id": merchant_id})).mappings().first()
    if not row: raise HTTPException(status_code=404, detail="Payment intent not found")
    return dict(row)
