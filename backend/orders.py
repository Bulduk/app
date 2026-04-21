"""Limit orders + stop-loss module.

- limit_buy: execute buy when yes/no price <= trigger_price
- stop_loss: auto-close a position when current side price <= trigger_price

A simple background worker polls every ~2 seconds and fires eligible orders.
"""
import uuid
import logging
import asyncio
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional

from auth import get_current_user
from pricing import (
    DEFAULT_LIQUIDITY, market_snapshot, trade_cost, shares_for_cost,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/orders", tags=["orders"])


class LimitOrderIn(BaseModel):
    market_id: str
    side: str = Field(pattern="^(YES|NO)$")
    trigger_price: float = Field(gt=0.01, lt=1.0)  # dollar price 0-1
    budget: float = Field(gt=0)


class StopLossIn(BaseModel):
    position_id: str
    trigger_price: float = Field(gt=0.01, lt=1.0)


@router.post("/limit")
async def create_limit_order(payload: LimitOrderIn, user: dict = Depends(get_current_user)):
    from server import db
    market = await db.markets.find_one({"id": payload.market_id}, {"_id": 0})
    if not market:
        raise HTTPException(status_code=404, detail="Market not found")
    if market.get("status") != "open":
        raise HTTPException(status_code=400, detail="Market is not open")
    if user["balance"] < payload.budget:
        raise HTTPException(status_code=400, detail="Insufficient balance")

    # escrow the budget
    await db.users.update_one({"id": user["id"]}, {"$inc": {"balance": -payload.budget}})
    order = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "username": user.get("username", ""),
        "market_id": payload.market_id,
        "type": "limit_buy",
        "side": payload.side,
        "trigger_price": payload.trigger_price,
        "budget": payload.budget,
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.orders.insert_one(order)
    order.pop("_id", None)
    return order


@router.post("/stop-loss")
async def create_stop_loss(payload: StopLossIn, user: dict = Depends(get_current_user)):
    from server import db
    pos = await db.positions.find_one({"id": payload.position_id, "user_id": user["id"]}, {"_id": 0})
    if not pos or pos["shares"] <= 0:
        raise HTTPException(status_code=404, detail="Position not found")
    # cancel any existing stop-loss on this position
    await db.orders.update_many(
        {"user_id": user["id"], "position_id": payload.position_id, "status": "active", "type": "stop_loss"},
        {"$set": {"status": "cancelled", "cancelled_at": datetime.now(timezone.utc).isoformat()}},
    )
    order = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "username": user.get("username", ""),
        "market_id": pos["market_id"],
        "position_id": pos["id"],
        "type": "stop_loss",
        "side": pos["side"],
        "trigger_price": payload.trigger_price,
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.orders.insert_one(order)
    order.pop("_id", None)
    return order


@router.get("")
async def list_orders(user: dict = Depends(get_current_user)):
    from server import db
    cursor = db.orders.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).limit(100)
    orders = [o async for o in cursor]
    return {"orders": orders}


@router.post("/{order_id}/cancel")
async def cancel_order(order_id: str, user: dict = Depends(get_current_user)):
    from server import db
    order = await db.orders.find_one({"id": order_id, "user_id": user["id"]}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order["status"] != "active":
        raise HTTPException(status_code=400, detail="Order is not active")
    # refund escrow if limit_buy
    if order["type"] == "limit_buy":
        await db.users.update_one({"id": user["id"]}, {"$inc": {"balance": order["budget"]}})
    await db.orders.update_one(
        {"id": order_id},
        {"$set": {"status": "cancelled", "cancelled_at": datetime.now(timezone.utc).isoformat()}},
    )
    return {"ok": True}


# ---------- worker ----------
async def _fire_limit_buy(db, order: dict, market: dict):
    b = market.get("liquidity", DEFAULT_LIQUIDITY)
    q_yes, q_no = market["q_yes"], market["q_no"]
    try:
        shares = shares_for_cost(q_yes, q_no, order["side"], order["budget"], b)
        cost = trade_cost(q_yes, q_no, order["side"], shares, b)
    except Exception:
        return False

    if shares <= 0.001:
        return False

    # update market q
    if order["side"] == "YES":
        new_q_yes, new_q_no = q_yes + shares, q_no
    else:
        new_q_yes, new_q_no = q_yes, q_no + shares
    snap = market_snapshot(new_q_yes, new_q_no, b)
    await db.markets.update_one(
        {"id": market["id"]},
        {"$set": {
            "q_yes": new_q_yes, "q_no": new_q_no,
            "yes_price": snap["yes_price"], "no_price": snap["no_price"],
        }, "$inc": {"volume": cost, "trades_count": 1}},
    )
    # refund unused budget
    refund = order["budget"] - cost
    if refund > 0.001:
        await db.users.update_one({"id": order["user_id"]}, {"$inc": {"balance": refund}})

    # upsert position
    avg_price = cost / shares if shares else 0
    existing = await db.positions.find_one(
        {"user_id": order["user_id"], "market_id": market["id"], "side": order["side"]},
        {"_id": 0},
    )
    if existing and existing["shares"] > 0:
        total_shares = existing["shares"] + shares
        basis = existing["shares"] * existing["avg_price"] + cost
        await db.positions.update_one(
            {"id": existing["id"]},
            {"$set": {"shares": total_shares, "avg_price": basis / total_shares,
                      "updated_at": datetime.now(timezone.utc).isoformat()}},
        )
    else:
        await db.positions.insert_one({
            "id": str(uuid.uuid4()),
            "user_id": order["user_id"],
            "market_id": market["id"],
            "side": order["side"],
            "shares": shares,
            "avg_price": avg_price,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
    # trade record
    await db.trades.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": order["user_id"],
        "username": order.get("username", ""),
        "market_id": market["id"],
        "side": order["side"],
        "shares": round(shares, 4),
        "cost": round(cost, 2),
        "avg_price": round(avg_price, 4),
        "source": "limit",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    await db.price_history.insert_one({
        "market_id": market["id"],
        "yes_price": snap["yes_price"],
        "no_price": snap["no_price"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    await db.orders.update_one(
        {"id": order["id"]},
        {"$set": {"status": "filled",
                  "filled_shares": round(shares, 4),
                  "filled_cost": round(cost, 2),
                  "filled_at": datetime.now(timezone.utc).isoformat()}},
    )
    return True


async def _fire_stop_loss(db, order: dict, market: dict):
    pos = await db.positions.find_one({"id": order.get("position_id"), "user_id": order["user_id"]}, {"_id": 0})
    if not pos or pos["shares"] <= 0:
        await db.orders.update_one({"id": order["id"]}, {"$set": {"status": "cancelled"}})
        return False
    b = market.get("liquidity", DEFAULT_LIQUIDITY)
    q_yes, q_no = market["q_yes"], market["q_no"]
    shares = pos["shares"]
    current_price = market["yes_price"] if pos["side"] == "YES" else market["no_price"]
    proceeds = shares * current_price
    if pos["side"] == "YES":
        new_q_yes, new_q_no = max(0.0, q_yes - shares), q_no
    else:
        new_q_yes, new_q_no = q_yes, max(0.0, q_no - shares)
    snap = market_snapshot(new_q_yes, new_q_no, b)
    await db.markets.update_one(
        {"id": market["id"]},
        {"$set": {"q_yes": new_q_yes, "q_no": new_q_no,
                  "yes_price": snap["yes_price"], "no_price": snap["no_price"]},
         "$inc": {"volume": proceeds, "trades_count": 1}},
    )
    await db.users.update_one({"id": order["user_id"]}, {"$inc": {"balance": proceeds}})
    await db.positions.update_one({"id": pos["id"]}, {"$set": {"shares": 0,
        "updated_at": datetime.now(timezone.utc).isoformat()}})
    await db.trades.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": order["user_id"],
        "username": order.get("username", ""),
        "market_id": market["id"],
        "side": f"SL_{pos['side']}",
        "shares": round(shares, 4),
        "cost": round(-proceeds, 2),
        "avg_price": round(current_price, 4),
        "source": "stop_loss",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    await db.orders.update_one(
        {"id": order["id"]},
        {"$set": {"status": "filled", "filled_price": round(current_price, 4),
                  "filled_proceeds": round(proceeds, 2),
                  "filled_at": datetime.now(timezone.utc).isoformat()}},
    )
    return True


async def orders_worker_loop(db, interval: int = 3):
    from websocket_manager import manager
    while True:
        try:
            fired_any = False
            cursor = db.orders.find({"status": "active"}, {"_id": 0})
            async for order in cursor:
                market = await db.markets.find_one({"id": order["market_id"]}, {"_id": 0})
                if not market or market.get("status") != "open":
                    continue
                current_price = market["yes_price"] if order["side"] == "YES" else market["no_price"]
                if order["type"] == "limit_buy" and current_price <= order["trigger_price"]:
                    if await _fire_limit_buy(db, order, market):
                        fired_any = True
                elif order["type"] == "stop_loss" and current_price <= order["trigger_price"]:
                    if await _fire_stop_loss(db, order, market):
                        fired_any = True
            if fired_any:
                # broadcast tick so UIs update
                await manager.broadcast({"type": "orders_fired"})
        except Exception as e:
            logger.error(f"Orders worker error: {e}")
        await asyncio.sleep(interval)
