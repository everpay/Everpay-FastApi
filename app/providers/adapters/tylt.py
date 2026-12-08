from __future__ import annotations
import hashlib,hmac,json,os
from urllib.parse import urlparse
from app.providers.base import HttpProvider,ProviderNotConfigured,amount_2dp
from app.providers.contracts import PaymentCommand,PaymentResult
class TyltOpenBankingAdapter(HttpProvider):
 name="tylt_openbanking"; endpoint="https://api.tylt.money/v2/prime-fiat/instance/payin"
 async def create_checkout(self,c:PaymentCommand)->PaymentResult:
  c.validate(); currency=c.currency.upper()
  if currency not in {"EUR","GBP"}:return self.failure(self.name,"OPEN_BANKING_CURRENCY","Tylt Open Banking supports EUR and GBP")
  key,secret=os.getenv("TYLT_API_KEY"),os.getenv("TYLT_API_SECRET")
  if not key or not secret:raise ProviderNotConfigured("TYLT_API_KEY and TYLT_API_SECRET required")
  callback=c.callback_url or os.getenv("TYLT_OPENBANKING_CALLBACK_URL")
  if not callback or urlparse(callback).scheme!="https":raise ValueError("HTTPS Tylt callback required")
  redirect=c.success_url or "https://everpayinc.com/pay"; u=urlparse(redirect); host=(u.hostname or "").lower()
  if u.scheme!="https" or not (host=="everpayinc.com" or host.endswith(".everpayinc.com")):redirect="https://everpayinc.com/pay"
  origin=os.getenv("TYLT_MERCHANT_ORIGIN","https://everpayinc.com")
  if urlparse(origin).scheme!="https":raise ValueError("Tylt merchant origin must use HTTPS")
  body={"merchantOrderId":c.order_id,"callBackUrl":callback,"redirectUrl":redirect,"amount":float(c.amount),"currencySymbol":currency,"cryptoUi":0,"merchantDetails":{"merchantName":"Everpay","merchantUrl":origin,"merchantInternalId":c.merchant_id},"userDetails":{"email":c.customer_email} if c.customer_email else {}}
  raw=json.dumps(body,separators=(",",":"),ensure_ascii=False); sig=hmac.new(secret.encode(),raw.encode(),hashlib.sha256).hexdigest()
  code,p=await self.request_json("POST",self.endpoint,headers={"Content-Type":"application/json","X-TLP-APIKEY":key,"X-TLP-SIGNATURE":sig,"Idempotency-Key":c.idempotency_key},raw_body=raw)
  d=p.get("data") if isinstance(p.get("data"),dict) else p; url=d.get("url"); ref=d.get("instanceId"); h=(urlparse(str(url)).hostname or "").lower()
  if code>=400 or not url or not ref or not (h=="tylt.money" or h.endswith(".tylt.money")):return self.failure(self.name,"TYLT_PAYIN_FAILED",str(p.get("message") or p.get("error") or "Tylt hosted bank page not returned"),p)
  return PaymentResult(provider=self.name,status="redirect",provider_reference=str(ref),redirect_url=url,amount=amount_2dp(c.amount),currency=currency,provider_status="redirect",raw=p)
