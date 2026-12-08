from __future__ import annotations
import os
from app.providers.base import HttpProvider,ProviderNotConfigured,amount_2dp
from app.providers.contracts import PaymentCommand,PaymentResult
class SmartFastPayAdapter(HttpProvider):
 name="smartfastpay"
 async def create_checkout(self,c:PaymentCommand)->PaymentResult:
  c.validate()
  if c.payment_method.lower()!="pix":return self.failure(self.name,"METHOD_UNSUPPORTED","SmartFastPay supports PIX only")
  token=os.getenv("SMARTFASTPAY_API_TOKEN")
  if not token:raise ProviderNotConfigured("SMARTFASTPAY_API_TOKEN required; simulation disabled")
  if not c.customer_document_number or not c.customer_document_type:raise ValueError("Verified customer document is required")
  callback=c.callback_url or os.getenv("SMARTFASTPAY_WEBHOOK_URL")
  if not callback or not callback.startswith("https://"):raise ValueError("HTTPS SmartFastPay webhook URL required")
  base="https://api.smartfastpay.com" if os.getenv("SMARTFASTPAY_ENV")=="live" else "https://sandbox.smartfastpay.com"
  body={"customer":{"id":c.merchant_id+":"+c.order_id,"name":c.customer_name or "Customer","email":c.customer_email or "customer@example.com","document":{"type":c.customer_document_type,"number":c.customer_document_number}},"country":"BRA","payment_method":"pix","notification_url":callback,"transaction":{"id":c.order_id,"currency":"BRL" if c.currency.upper()=="BRL" else "USD","amount":float(c.amount)}}
  code,p=await self.request_json("POST",base+"/v1/payin",headers={"Content-Type":"application/json","Authorization":f"Bearer {token}","Idempotency-Key":c.idempotency_key},body=body)
  if code>=400:return self.failure(self.name,str(code),str(p.get("message") or "SmartFastPay request failed"),p)
  return PaymentResult(provider=self.name,status="pending",provider_reference=str(p.get("id") or c.order_id),amount=amount_2dp(c.amount),currency=c.currency.upper(),provider_status=str(p.get("status") or "pending"),raw=p)
