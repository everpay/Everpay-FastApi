from __future__ import annotations
import hashlib,json,os,secrets,time
from app.providers.base import HttpProvider,ProviderNotConfigured,amount_2dp
from app.providers.contracts import PaymentCommand,PaymentResult
class CregisAdapter(HttpProvider):
 name="cregis"
 @staticmethod
 def sign(params:dict,key:str)->str:
  pairs=[]
  for k,v in params.items():
   if k.lower()=="sign" or v is None or v=="":continue
   pairs.append((k,json.dumps(v,separators=(",",":"),ensure_ascii=False) if isinstance(v,(dict,list)) else str(v)))
  return hashlib.md5((key+"".join(k+v for k,v in sorted(pairs))).encode()).hexdigest()
 async def create_checkout(self,c:PaymentCommand)->PaymentResult:
  c.validate(); base=os.getenv("CREGIS_PE_BASE_URL"); pid=os.getenv("CREGIS_PE_PROJECT_ID"); key=os.getenv("CREGIS_PE_API_KEY"); cb=c.callback_url or os.getenv("CREGIS_PE_CALLBACK_URL")
  if not base or not pid or not key or not cb:raise ProviderNotConfigured("Cregis base URL, project ID, API key and HTTPS callback are required")
  if not all(x.startswith("https://") for x in (base,cb)):raise ValueError("Cregis URLs must use HTTPS")
  body={"order_id":c.order_id,"order_amount":amount_2dp(c.amount),"order_currency":c.currency.upper(),"payer_id":c.merchant_id,"success_url":c.success_url or "https://everpayinc.com/checkout/thank-you","cancel_url":c.cancel_url or "https://everpayinc.com/checkout/declined","callback_url":cb,"valid_time":60,"language":"en","pid":int(pid),"nonce":"".join(secrets.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(6)),"timestamp":int(time.time()*1000)}
  if c.customer_email:body["payer_email"]=c.customer_email
  if c.customer_name:body["payer_name"]=c.customer_name
  if c.description:body["remark"]=c.description[:200]
  body["sign"]=self.sign(body,key); code,p=await self.request_json("POST",base.rstrip("/")+"/api/v2/checkout",headers={"Content-Type":"application/json","Idempotency-Key":c.idempotency_key},body=body)
  d=p.get("data") if isinstance(p.get("data"),dict) else {}
  if code>=400 or str(p.get("code"))!="00000" or not d.get("checkout_url"):return self.failure(self.name,str(p.get("code") or code),str(p.get("msg") or "Cregis order creation failed"),p)
  return PaymentResult(provider=self.name,status="redirect",provider_reference=str(d.get("cregis_id") or c.order_id),redirect_url=d["checkout_url"],amount=amount_2dp(c.amount),currency=c.currency.upper(),provider_status="created",raw=p)
