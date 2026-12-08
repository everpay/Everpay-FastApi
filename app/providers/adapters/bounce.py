from __future__ import annotations
import base64,hashlib,hmac,json,os,time
from urllib.parse import urlparse
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from app.providers.base import HttpProvider,ProviderNotConfigured,amount_2dp
from app.providers.contracts import PaymentCommand,PaymentResult
class BounceAdapter(HttpProvider):
 name="bounce"
 async def create_checkout(self,c:PaymentCommand)->PaymentResult:
  c.validate(); kid=os.getenv("BOUNCE_KEY_ID"); pem=os.getenv("BOUNCE_PRIVATE_KEY"); secret=os.getenv("BOUNCE_WEBHOOK_SECRET")
  if not kid or not pem or not secret: raise ProviderNotConfigured("Bounce credentials and webhook secret are required")
  env=os.getenv("BOUNCE_ENV","live").lower(); base=os.getenv("BOUNCE_BASE_URL") or ("https://api.bouncesandbox.dev-page.site/api/v1" if env=="sandbox" else "https://api.bouncecredits.com/api/v1")
  key=serialization.load_pem_private_key(pem.replace("\\n","\n").encode(),password=None)
  if not isinstance(key,Ed25519PrivateKey): raise ValueError("Bounce key must be Ed25519 PKCS8")
  redirect=c.success_url or "https://pay.everpayinc.com/checkout/thank-you"; u=urlparse(redirect)
  if u.scheme!="https" or not (u.hostname=="everpayinc.com" or (u.hostname or "").endswith(".everpayinc.com")): redirect="https://pay.everpayinc.com/checkout/thank-you"
  body={"fiatAmount":float(c.amount),"fiat":c.currency.upper(),"referenceId":c.order_id,"description":(c.description or f"Payment {c.order_id}")[:200],"redirectUrl":redirect}
  if c.customer_email: body["email"]=c.customer_email
  if c.metadata: body["metadata"]=c.metadata
  raw=json.dumps(body,separators=(",",":"),ensure_ascii=False); ts=str(int(time.time())); sig=base64.urlsafe_b64encode(key.sign(f"{ts}.{raw}".encode())).decode().rstrip("=")
  code,p=await self.request_json("POST",base.rstrip("/")+"/checkout/sessions",headers={"Content-Type":"application/json","X-BounceMoney-Key-Id":kid,"X-BounceMoney-Timestamp":ts,"X-BounceMoney-Signature":f"v1={sig}","Idempotency-Key":c.idempotency_key},raw_body=raw)
  d=p.get("data") if isinstance(p.get("data"),dict) else {}; url=d.get("url"); ref=d.get("id"); host=(urlparse(str(url)).hostname or "").lower()
  if code>=400 or not url or not ref or urlparse(str(url)).scheme!="https" or not (host=="bouncecredits.com" or host.endswith(".bouncecredits.com")): return self.failure(self.name,str(code),str(p.get("message") or "Bounce session failed"),p)
  return PaymentResult(provider=self.name,status="redirect",provider_reference=str(ref),redirect_url=url,amount=amount_2dp(c.amount),currency=c.currency.upper(),provider_status="awaiting_webhook",raw=p)
 @staticmethod
 def verify_webhook(raw:bytes,header:str,secret:str,now:int|None=None)->bool:
  parts=dict(x.strip().split("=",1) for x in header.split(",") if "=" in x); ts=parts.get("t"); sig=parts.get("v1")
  if not ts or not sig or not ts.isdigit() or abs((now or int(time.time()))-int(ts))>172800:return False
  expected=base64.urlsafe_b64encode(hmac.new(secret.encode(),ts.encode()+b"."+raw,hashlib.sha256).digest()).decode().rstrip("=")
  return hmac.compare_digest(expected,sig)
