"""Stripe checkout integration via emergentintegrations.

- Fixed packages (server-defined, no frontend price manipulation)
- Stripe key resolved from MongoDB config first (admin-set), env STRIPE_API_KEY as fallback
- Active only when admin toggle stripe_enabled is True
- Persists payment_transactions and credits user.balance once per session_id (idempotent)
"""
import os
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends, Request
from pydantic import BaseModel, Field
from typing import Optional

from auth import get_current_user
from emergentintegrations.payments.stripe.checkout import (
    StripeCheckout, CheckoutSessionRequest,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/payments", tags=["payments"])

# Fixed deposit packages — amounts are server-side authoritative (USD)
PACKAGES = {
    "starter":   {"amount":  10.0, "label": "Starter"},
    "trader":    {"amount":  50.0, "label": "Trader"},
    "pro":       {"amount": 100.0, "label": "Pro"},
    "whale":     {"amount": 500.0, "label": "Whale"},
}


class CheckoutIn(BaseModel):
    package_id: str
    origin_url: str = Field(..., description="frontend origin from window.location.origin")


async def _get_stripe(db) -> StripeCheckout:
    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}
    if not cfg.get("stripe_enabled"):
        raise HTTPException(status_code=503, detail="Stripe is disabled by admin")
    api_key = cfg.get("stripe_api_key") or os.environ.get("STRIPE_API_KEY", "")
    if not api_key:
        raise HTTPException(status_code=503, detail="Stripe API key is not configured")
    return StripeCheckout(api_key=api_key, webhook_url="")  # webhook_url unused for our flow


@router.get("/packages")
async def list_packages():
    return {"packages": [{"id": k, **v} for k, v in PACKAGES.items()]}


@router.post("/v1/checkout/session")
async def create_checkout_session(payload: CheckoutIn, user: dict = Depends(get_current_user)):
    from server import db
    if payload.package_id not in PACKAGES:
        raise HTTPException(status_code=400, detail="Invalid package")
    pkg = PACKAGES[payload.package_id]

    stripe = await _get_stripe(db)
    success_url = f"{payload.origin_url.rstrip('/')}/?stripe_session_id={{CHECKOUT_SESSION_ID}}"
    cancel_url = f"{payload.origin_url.rstrip('/')}/?stripe_cancelled=1"

    req = CheckoutSessionRequest(
        amount=float(pkg["amount"]),
        currency="usd",
        success_url=success_url,
        cancel_url=cancel_url,
        metadata={
            "user_id": user["id"],
            "package_id": payload.package_id,
            "source": "betyes_wallet",
        },
    )
    session = await stripe.create_checkout_session(req)

    # persist pending transaction
    await db.payment_transactions.insert_one({
        "session_id": session.session_id,
        "user_id": user["id"],
        "username": user.get("username", ""),
        "package_id": payload.package_id,
        "amount": float(pkg["amount"]),
        "currency": "usd",
        "payment_status": "initiated",
        "credited": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "metadata": {"source": "betyes_wallet"},
    })
    return {"url": session.url, "session_id": session.session_id}


@router.get("/v1/checkout/status/{session_id}")
async def get_checkout_status(session_id: str, user: dict = Depends(get_current_user)):
    from server import db
    tx = await db.payment_transactions.find_one({"session_id": session_id, "user_id": user["id"]}, {"_id": 0})
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")

    # Default safe response if upstream retrieval fails
    safe = {
        "session_id": session_id,
        "status": tx.get("checkout_status", "open"),
        "payment_status": tx.get("payment_status", "unpaid"),
        "amount": float(tx["amount"]),
        "currency": tx.get("currency", "usd"),
        "credited": bool(tx.get("credited", False)),
    }

    try:
        stripe = await _get_stripe(db)
        status = await stripe.get_checkout_status(session_id)
    except HTTPException:
        # admin disabled stripe or key missing — return last-known state
        return safe
    except Exception as e:
        logger.warning(f"Stripe status retrieve failed for {session_id}: {e}")
        return safe

    new_status = status.payment_status
    update = {"payment_status": new_status, "checkout_status": status.status,
              "updated_at": datetime.now(timezone.utc).isoformat()}

    # idempotent credit: only once
    if new_status == "paid" and not tx.get("credited"):
        update["credited"] = True
        update["credited_at"] = datetime.now(timezone.utc).isoformat()
        await db.users.update_one({"id": user["id"]}, {"$inc": {"balance": float(tx["amount"])}})
    await db.payment_transactions.update_one({"session_id": session_id}, {"$set": update})

    return {
        "session_id": session_id,
        "status": status.status,
        "payment_status": status.payment_status,
        "amount": float(tx["amount"]),
        "currency": tx.get("currency", "usd"),
        "credited": update.get("credited", tx.get("credited", False)),
    }


@router.post("/webhook/stripe")
async def stripe_webhook(request: Request):
    """Stripe webhook — credits balance once on `checkout.session.completed`."""
    from server import db
    body = await request.body()
    signature = request.headers.get("Stripe-Signature", "")
    try:
        cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}
        api_key = cfg.get("stripe_api_key") or os.environ.get("STRIPE_API_KEY", "")
        stripe = StripeCheckout(api_key=api_key, webhook_url="")
        event = await stripe.handle_webhook(body, signature)
    except Exception as e:
        logger.warning(f"Webhook verify failed: {e}")
        raise HTTPException(status_code=400, detail="Invalid webhook")

    # event has: event_type, event_id, session_id, payment_status, metadata
    if event.event_type and "completed" in event.event_type and event.payment_status == "paid":
        tx = await db.payment_transactions.find_one({"session_id": event.session_id}, {"_id": 0})
        if tx and not tx.get("credited"):
            await db.users.update_one({"id": tx["user_id"]}, {"$inc": {"balance": float(tx["amount"])}})
            await db.payment_transactions.update_one(
                {"session_id": event.session_id},
                {"$set": {"credited": True, "payment_status": "paid",
                          "credited_at": datetime.now(timezone.utc).isoformat()}},
            )
    return {"received": True}


@router.get("/transactions")
async def my_transactions(user: dict = Depends(get_current_user)):
    from server import db
    cursor = db.payment_transactions.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(30)
    txs = [t async for t in cursor]
    return {"transactions": txs}
