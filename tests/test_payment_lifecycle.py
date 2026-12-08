import pytest
from pydantic import ValidationError
from app.payments.schemas import PaymentIntentCreate, TokenizedPaymentMethodCreate
from app.payments.service import request_fingerprint

def test_vgs_alias_schema_rejects_raw_pan():
    with pytest.raises(ValidationError):
        TokenizedPaymentMethodCreate(merchant_id="00000000-0000-0000-0000-000000000001", customer_reference="c", vgs_alias="4242424242424242")

def test_vgs_alias_schema_rejects_unexpected_pan_fields():
    with pytest.raises(ValidationError):
        TokenizedPaymentMethodCreate(merchant_id="00000000-0000-0000-0000-000000000001", customer_reference="c", vgs_alias="tok_alias_123456", card_number="4242424242424242")

def test_card_payment_intent_requires_vaulted_method():
    with pytest.raises(ValidationError):
        PaymentIntentCreate(merchant_id="00000000-0000-0000-0000-000000000001", amount="10.00", currency="usd", payment_method="card")
    request = PaymentIntentCreate(merchant_id="00000000-0000-0000-0000-000000000001", amount="10.00", currency="usd", payment_method="card", payment_method_id="00000000-0000-0000-0000-000000000002")
    assert request.currency == "USD"
    assert request.payment_method == "card"

def test_payment_intent_rejects_sensitive_metadata():
    with pytest.raises(ValidationError):
        PaymentIntentCreate(merchant_id="00000000-0000-0000-0000-000000000001", amount="10.00", currency="USD", payment_method="bank_transfer", metadata={"customer": {"cardNumber": "4242424242424242"}})

def test_fingerprint_is_order_independent():
    assert request_fingerprint({"a": 1, "b": 2}) == request_fingerprint({"b": 2, "a": 1})

@pytest.mark.parametrize("amount", ["0", "-1"])
def test_payment_intent_rejects_nonpositive_amount(amount):
    with pytest.raises(ValidationError):
        PaymentIntentCreate(merchant_id="00000000-0000-0000-0000-000000000001", amount=amount, currency="USD", payment_method="bank_transfer")
