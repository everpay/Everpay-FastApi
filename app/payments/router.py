from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from app.core.auth import AuthContext, get_auth_context
from app.payments.merchant_access import assert_merchant_access
from app.payments.schemas import PaymentIntentCreate, TokenizedPaymentMethodCreate
from app.payments.service import create_intent, get_intent, save_vgs_alias

router = APIRouter(tags=["payments"])

@router.post("/payment-methods/tokenized", status_code=status.HTTP_201_CREATED)
async def create_tokenized_payment_method(payload: TokenizedPaymentMethodCreate,
        context: AuthContext = Depends(get_auth_context)):
    await assert_merchant_access(context, str(payload.merchant_id))
    method = await save_vgs_alias(merchant_id=str(payload.merchant_id),
        customer_reference=payload.customer_reference, alias=payload.vgs_alias)
    return {"payment_method": method, "vault": "vgs", "raw_card_data_received": False}

@router.post("/payment-intents", status_code=status.HTTP_201_CREATED)
async def create_payment_intent(payload: PaymentIntentCreate,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        context: AuthContext = Depends(get_auth_context)):
    if not idempotency_key or len(idempotency_key) < 8 or len(idempotency_key) > 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key header must be 8–128 characters")
    await assert_merchant_access(context, str(payload.merchant_id))
    intent, created = await create_intent(merchant_id=str(payload.merchant_id), amount=payload.amount,
        currency=payload.currency, payment_method=payload.payment_method,
        payment_method_id=str(payload.payment_method_id) if payload.payment_method_id else None,
        customer_reference=payload.customer_reference, idempotency_key=idempotency_key, metadata=payload.metadata)
    response = {"payment_intent": intent, "created": created,
                "execution": "not_dispatched", "message": "Payment intent persisted; processor dispatch is not enabled in this release."}
    return JSONResponse(status_code=201 if created else 200, content=jsonable_encoder(response))

@router.get("/payment-intents/{intent_id}")
async def retrieve_payment_intent(intent_id: str, merchant_id: str,
        context: AuthContext = Depends(get_auth_context)):
    await assert_merchant_access(context, merchant_id)
    return {"payment_intent": await get_intent(merchant_id=merchant_id, intent_id=intent_id)}
