from decimal import Decimal
import base64,hashlib,hmac
from app.providers.adapters.bounce import BounceAdapter
from app.providers.adapters.cregis import CregisAdapter
from app.providers.contracts import PaymentCommand
from app.providers.registry import ADAPTERS,PROVIDER_COVERAGE

def command(**kwargs):
 d=dict(merchant_id="m_123",amount=Decimal("12.34"),currency="EUR",payment_method="bank_transfer",idempotency_key="idem-123",order_id="order-123",callback_url="https://api.everpayinc.com/webhooks/provider")
 d.update(kwargs); return PaymentCommand(**d)

def test_cregis_signing():
 p={"pid":12,"nonce":"abc123","timestamp":1700000000,"order_id":"o1","empty":""}
 canonical="".join(k+str(v) for k,v in sorted((k,v) for k,v in p.items() if v!=""))
 assert CregisAdapter.sign(p,"secret")==hashlib.md5(("secret"+canonical).encode()).hexdigest()

def test_bounce_webhook_signature():
 body=b'{"type":"checkout.session.completed"}'; ts="1700000000"; secret="webhook-secret"
 sig=base64.urlsafe_b64encode(hmac.new(secret.encode(),ts.encode()+b"."+body,hashlib.sha256).digest()).decode().rstrip("=")
 assert BounceAdapter.verify_webhook(body,f"t={ts},v1={sig}",secret,now=1700000000)
 assert not BounceAdapter.verify_webhook(body+b" ",f"t={ts},v1={sig}",secret,now=1700000000)

def test_registry_fail_closed():
 assert set(ADAPTERS)=={"bounce","cregis","makapay","paygate10","smartfastpay","tylt_openbanking"}
 assert not PROVIDER_COVERAGE["shieldhub"]["executable"]
 assert not PROVIDER_COVERAGE["matrix"]["executable"]

def test_command_validation():
 command().validate()
 try: command(amount=Decimal("0")).validate()
 except ValueError as exc: assert "positive" in str(exc)
 else: raise AssertionError("zero amount should be rejected")
