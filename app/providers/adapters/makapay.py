from __future__ import annotations
import os,uuid
from decimal import Decimal,ROUND_HALF_UP
from app.providers.base import HttpProvider,ProviderNotConfigured,amount_2dp
from app.providers.contracts import PaymentCommand,PaymentResult
class MakaPayAdapter(HttpProvider):
 name="makapay"; base="https://makapp.xyz/api/v1"
 async def create_checkout(self,c:PaymentCommand)->PaymentResult:
  c.validate(); key=os.getenv("MAKAPAY_API_KEY"); secret=os.getenv("MAKAPAY_API_SECRET")
  if not key or not secret:raise ProviderNotConfigured("MakaPay API key and secret required")
  def headers(r):return {"Accept":"application/json","Content-Type":"application/json","X-API-KEY":key,"X-API-SECRET":secret,"X-Request-Id":r}
  code,m=await self.request_json("GET",self.base+"/payment-methods",headers=headers("ep_"+uuid.uuid4().hex[:12]))
  if code>=400:return self.failure(self.name,str(code),"MakaPay method lookup failed",m)
  methods=m.get("data") if isinstance(m.get("data"),list) else []
  chosen=next((x for x in methods if x.get("code")=="sslcommerz" and x.get("status")=="active"),None) or next((x for x in methods if x.get("status")=="active"),None)
  if not chosen or chosen.get("id") is None:return self.failure(self.name,"NO_ACTIVE_METHOD","No active MakaPay payment method",m)
  body={"payment_method_id":str(chosen["id"]),"provider_code":chosen.get("code"),"amount":int(c.amount.quantize(Decimal("1"),rounding=ROUND_HALF_UP)),"currency":c.currency.upper(),"reference":c.order_id,"customer_email":c.customer_email or "customer@example.com","request_payload":{"product_name":c.description or f"Payment {c.order_id}","return_url":c.success_url or "https://everpayinc.com/transactions?status=completed"},"process_now":True}
  code,p=await self.request_json("POST",self.base+"/payments/initiate",headers=headers(c.idempotency_key),body=body)
  if code>=400 or p.get("success") is not True:return self.failure(self.name,str(code),str(p.get("message") or "MakaPay initiation failed"),p)
  d=p.get("data") if isinstance(p.get("data"),dict) else {}; tx=d.get("transaction") if isinstance(d.get("transaction"),dict) else {}; url=d.get("checkout_url")
  return PaymentResult(provider=self.name,status="redirect" if url else "pending",provider_reference=str(tx.get("trx_id") or c.order_id),redirect_url=url,amount=amount_2dp(c.amount),currency=c.currency.upper(),provider_status=str(tx.get("status") or "processing"),raw=p)
