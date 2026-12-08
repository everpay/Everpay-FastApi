from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal, Protocol

PaymentStatus = Literal["redirect", "pending", "approved", "declined", "failed", "unknown"]

@dataclass(frozen=True)
class PaymentCommand:
    merchant_id: str
    amount: Decimal
    currency: str
    payment_method: str
    idempotency_key: str
    order_id: str
    customer_email: str | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    customer_document_type: str | None = None
    customer_document_number: str | None = None
    description: str | None = None
    success_url: str | None = None
    cancel_url: str | None = None
    callback_url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if not self.merchant_id.strip(): raise ValueError("merchant_id is required")
        if not self.amount.is_finite() or self.amount <= 0: raise ValueError("amount must be a positive finite decimal")
        if len(self.currency) != 3 or not self.currency.isalpha(): raise ValueError("currency must be an ISO-4217 code")
        if not self.idempotency_key.strip(): raise ValueError("idempotency_key is required")
        if not self.order_id.strip(): raise ValueError("order_id is required")

@dataclass(frozen=True)
class PaymentResult:
    provider: str
    status: PaymentStatus
    provider_reference: str | None = None
    redirect_url: str | None = None
    amount: str | None = None
    currency: str | None = None
    provider_status: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

class ProviderAdapter(Protocol):
    name: str
    async def create_checkout(self, command: PaymentCommand) -> PaymentResult: ...
