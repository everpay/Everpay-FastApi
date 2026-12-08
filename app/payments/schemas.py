from __future__ import annotations
from decimal import Decimal
from typing import Any
from uuid import UUID
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, StringConstraints
from typing_extensions import Annotated

OpaqueAlias = Annotated[str, StringConstraints(min_length=12, max_length=512, strip_whitespace=True)]

class TokenizedPaymentMethodCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_id: UUID
    customer_reference: str = Field(min_length=1, max_length=128)
    vgs_alias: OpaqueAlias

    @field_validator("vgs_alias")
    @classmethod
    def reject_raw_card_number(cls, value: str) -> str:
        if value.isdigit() and 12 <= len(value) <= 19:
            raise ValueError("Raw card numbers are not accepted; submit a VGS alias")
        return value

class PaymentIntentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    merchant_id: UUID
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    currency: str = Field(min_length=3, max_length=3)
    payment_method: str = Field(min_length=2, max_length=32)
    payment_method_id: UUID | None = None
    customer_reference: str | None = Field(default=None, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def reject_sensitive_metadata(self):
        def walk(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    normalized = re.sub(r"[^a-z]", "", str(key).lower())
                    if normalized in {"pan", "cardnumber", "cvv", "cvc", "securitycode", "cardcvc"}:
                        raise ValueError("payment metadata must not contain cardholder data")
                    walk(child)
            elif isinstance(value, list):
                for child in value: walk(child)
        walk(self.metadata)
        if self.payment_method == "card" and self.payment_method_id is None:
            raise ValueError("card payment requires a previously vaulted VGS payment_method_id")
        if self.payment_method != "card" and self.payment_method_id is not None:
            raise ValueError("payment_method_id is only valid for card payments")
        return self

    @field_validator("currency")
    @classmethod
    def currency_upper(cls, value: str) -> str:
        value = value.upper()
        if not value.isalpha():
            raise ValueError("currency must be an ISO-4217 code")
        return value

    @field_validator("payment_method")
    @classmethod
    def method_lower(cls, value: str) -> str:
        value = value.strip().lower()
        allowed = {"card", "bank_transfer", "open_banking", "pix", "crypto", "ach", "upi", "sepa_direct_debit"}
        if value not in allowed:
            raise ValueError("unsupported payment method")
        return value
