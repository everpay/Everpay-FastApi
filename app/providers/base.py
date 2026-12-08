from __future__ import annotations
import json
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse
import httpx
from app.providers.contracts import PaymentResult

class ProviderNotConfigured(RuntimeError): pass
class ProviderProtocolError(RuntimeError): pass

class HttpProvider:
    name = "provider"
    async def request_json(self, method: str, url: str, *, headers: dict[str,str] | None = None,
                           body: dict[str,Any] | None = None, raw_body: str | None = None):
        if urlparse(url).scheme != "https":
            raise ProviderProtocolError("Provider endpoint must use HTTPS")
        content = raw_body.encode() if raw_body is not None else (json.dumps(body,separators=(",",":"),ensure_ascii=False).encode() if body is not None else None)
        async with httpx.AsyncClient(timeout=httpx.Timeout(20,connect=5),follow_redirects=False) as client:
            response = await client.request(method,url,headers=headers,content=content)
        try: payload=response.json()
        except ValueError: payload={"message":"Provider returned a non-JSON response"}
        return response.status_code, payload if isinstance(payload,dict) else {"data":payload}
    @staticmethod
    def failure(name: str, code: str, message: str, payload: dict | None = None) -> PaymentResult:
        return PaymentResult(provider=name,status="failed",error_code=code,error_message=message,raw=payload or {})

def amount_2dp(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01")),"f")
