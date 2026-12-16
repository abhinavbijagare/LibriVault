from __future__ import annotations

import hashlib
import hmac
import uuid

import httpx
from fastapi import HTTPException

from app.config import settings


async def create_razorpay_order(amount_paise: int, receipt: str) -> dict:
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(status_code=503, detail="Online payments are not configured yet. Add your Razorpay test or live keys in the environment settings.")
    auth = (settings.razorpay_key_id, settings.razorpay_key_secret)
    payload = {"amount": amount_paise, "currency": "INR", "receipt": receipt}
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post("https://api.razorpay.com/v1/orders", json=payload, auth=auth)
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="The payment provider could not create an order. Please try again.")
    return response.json()


def verify_checkout_signature(order_id: str, payment_id: str, signature: str) -> bool:
    if not settings.razorpay_key_secret:
        return False
    message = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(settings.razorpay_key_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    if not settings.razorpay_webhook_secret:
        return False
    expected = hmac.new(settings.razorpay_webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def new_public_order_id() -> str:
    return str(uuid.uuid4())
