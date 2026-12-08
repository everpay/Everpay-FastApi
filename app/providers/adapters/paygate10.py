from __future__ import annotations
import os
from app.providers.base import HttpProvider,ProviderNotConfigured,amount_2dp
from app.providers.contracts import PaymentCommand,PaymentResult
class Paygate10Adapter(HttpProvider):
 name="paygate10"
 async def create_checkout(self,c:PaymentCommand)->PaymentResult:
  c.validate(); key=os.getenv("PG10_PK_API_KEY")
  if not key:raise ProviderNotConfigured("PG10_PK_API_KEY required")
  method=c.payment_method.lower(); mid=os.getenv("PG10_PK_EP_MID") if method=="easypaisa" else os.getenv("PG10_PK_JC_MID")
  if not mid:raise ProviderNotConfigured("Paygate10 merchant ID for payment method required")
  callback=c.callback_url or os.getenv("PAYGATE10_WEBHOOK_URL")
  if not callback or not callback.startswith("https://"):raise ValueError("Paygate10 HTTPS webhook URL required")
  body={"merchant_id":mid,"order_id":c.order_id,"amount":amount_2dp(c.amount),"currency":c.currency.upper(),"customer_email":c.customer_email or "customer@example.com","customer_phone":c.customer_phone or "","customer_name":c.customer_name or "Customer","description":c.description or f"Payment {c.order_id}","payment_method":"easypaisa" if method=="easypaisa" else "jazzcash","return_url":c.success_url or "https://everpayinc.com/transactions?status=completed","notification_url":callback}
  code,p=await self.request_json("POST","https://api.paygate10.com/v1/payment/initiate",headers={"Content-Type":"application/json","X-API-KEY":key,"Idempotency-Key":c.idempotency_key},body=body)
  if code>=400 or p.get("success") is False:return self.failure(self.name,str(code),str(p.get("message") or "Paygate10 initiation failed"),p)
  url=p.get("checkout_url") or p.get("payment_url")
  return PaymentResult(provider=self.name,status="redirect" if url else "pending",provider_reference=str(p.get("transaction_id") or p.get("id") or c.order_id),redirect_url=url,amount=amount_2dp(c.amount),currency=c.currency.upper(),provider_status=str(p.get("status") or "pending"),raw=p)
