"""Markets, trades, positions, orderbook, price history API."""
import uuid
import logging
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from typing import Optional, List

from auth import get_current_user
from pricing import (
    DEFAULT_LIQUIDITY, market_snapshot, trade_cost, shares_for_cost,
    yes_price as calc_yes, no_price as calc_no,
)
from ai_agent import get_or_generate_insight

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["markets"])


# ---------- Models ----------
class TradeIn(BaseModel):
    market_id: str
    side: str = Field(pattern="^(YES|NO)$")
    mode: str = Field(default="shares", pattern="^(shares|cash)$")
    amount: float = Field(gt=0)  # if mode=shares, # of shares; if mode=cash, USD budget


class PublicMarket(BaseModel):
    id: str
    category: str
    league: str
    icon: str
    question: str
    home_team: str
    away_team: str
    starts_at: Optional[str]
    status: str
    outcome: Optional[str]
    yes_price: float
    no_price: float
    volume: float
    trades_count: int
    created_at: str


def _serialize_market(m: dict) -> dict:
    return {
        "id": m["id"],
        "category": m.get("category", ""),
        "league": m.get("league", ""),
        "icon": m.get("icon", "●"),
        "question": m["question"],
        "home_team": m.get("home_team", ""),
        "away_team": m.get("away_team", ""),
        "starts_at": m.get("starts_at"),
        "status": m.get("status", "open"),
        "outcome": m.get("outcome"),
        "yes_price": round(m.get("yes_price", 0.5), 4),
        "no_price": round(m.get("no_price", 0.5), 4),
        "volume": round(m.get("volume", 0.0), 2),
        "trades_count": m.get("trades_count", 0),
        "created_at": m.get("created_at", ""),
    }


# ---------- Public endpoints ----------
@router.get("/markets")
async def list_markets(
    category: Optional[str] = None,
    status: str = "open",
    search: Optional[str] = None,
    sort: str = "volume",  # volume | starts_at | trending
    limit: int = 100,
):
    from server import db
    query = {}
    if status and status != "all":
        query["status"] = status
    if category and category.lower() != "all":
        query["category"] = category
    if search:
        query["$or"] = [
            {"question": {"$regex": search, "$options": "i"}},
            {"home_team": {"$regex": search, "$options": "i"}},
            {"away_team": {"$regex": search, "$options": "i"}},
        ]
    sort_field = {
        "volume": ("volume", -1),
        "starts_at": ("starts_at", 1),
        "trending": ("trades_count", -1),
    }.get(sort, ("volume", -1))
    cursor = db.markets.find(query, {"_id": 0}).sort(sort_field[0], sort_field[1]).limit(limit)
    markets = [_serialize_market(m) async for m in cursor]
    return {"markets": markets, "count": len(markets)}


@router.get("/markets/categories")
async def list_categories():
    from server import db
    pipeline = [
        {"$match": {"status": "open"}},
        {"$group": {"_id": "$category", "count": {"$sum": 1}, "volume": {"$sum": "$volume"}}},
        {"$sort": {"volume": -1}},
    ]
    cats = []
    async for c in db.markets.aggregate(pipeline):
        if c["_id"]:
            cats.append({"category": c["_id"], "count": c["count"], "volume": round(c["volume"], 2)})
    return {"categories": cats}


@router.get("/markets/{market_id}")
async def get_market(market_id: str):
    from server import db
    m = await db.markets.find_one({"id": market_id}, {"_id": 0})
    if not m:
        raise HTTPException(status_code=404, detail="Market not found")
    return _serialize_market(m)


@router.get("/markets/{market_id}/chart")
async def market_chart(market_id: str, limit: int = 200):
    from server import db
    cursor = db.price_history.find({"market_id": market_id}, {"_id": 0}).sort("timestamp", -1).limit(limit)
    pts = [p async for p in cursor]
    pts.reverse()
    return {"points": pts}


@router.get("/markets/{market_id}/trades")
async def market_trades(market_id: str, limit: int = 30):
    from server import db
    cursor = db.trades.find({"market_id": market_id}, {"_id": 0}).sort("timestamp", -1).limit(limit)
    trades = [t async for t in cursor]
    return {"trades": trades}


@router.get("/markets/{market_id}/orderbook")
async def market_orderbook(market_id: str):
    """Derive synthetic orderbook levels from current AMM curve."""
    from server import db
    m = await db.markets.find_one({"id": market_id}, {"_id": 0})
    if not m:
        raise HTTPException(status_code=404, detail="Market not found")
    b = m.get("liquidity", DEFAULT_LIQUIDITY)
    q_yes, q_no = m["q_yes"], m["q_no"]
    yes_bids = []
    yes_asks = []
    for step in [10, 50, 100, 250, 500]:
        # ask: cost to buy `step` YES shares
        cost = trade_cost(q_yes, q_no, "YES", step, b)
        avg_price = cost / step if step else 0
        yes_asks.append({"size": step, "price": round(avg_price, 4), "total_cost": round(cost, 2)})
        # bid: value from selling (= buying NO at current NO ask gives inverse)
        no_cost = trade_cost(q_yes, q_no, "NO", step, b)
        no_avg = no_cost / step if step else 0
        yes_bids.append({"size": step, "price": round(1 - no_avg, 4), "total_cost": round(no_cost, 2)})
    return {"yes_asks": yes_asks, "yes_bids": yes_bids, "spread": round(yes_asks[0]["price"] - yes_bids[0]["price"], 4)}


@router.get("/markets/{market_id}/ai")
async def market_ai(market_id: str, force: bool = False, user: dict = Depends(get_current_user)):
    from server import db
    ins = await get_or_generate_insight(db, market_id, force=force)
    if not ins:
        raise HTTPException(status_code=404, detail="Market not found")
    return ins


# ---------- Trading ----------
@router.post("/trade")
async def execute_trade(payload: TradeIn, user: dict = Depends(get_current_user)):
    from server import db
    market = await db.markets.find_one({"id": payload.market_id}, {"_id": 0})
    if not market:
        raise HTTPException(status_code=404, detail="Market not found")
    if market.get("status") != "open":
        raise HTTPException(status_code=400, detail="Market is not open for trading")

    b = market.get("liquidity", DEFAULT_LIQUIDITY)
    q_yes = market["q_yes"]
    q_no = market["q_no"]

    # safety cap: prevent absurd amounts that overflow the LMSR math
    MAX_CASH = 1_000_000.0
    MAX_SHARES = 100_000.0
    if payload.mode == "cash":
        budget = min(payload.amount, MAX_CASH)
        if budget > user["balance"] + 0.01:
            raise HTTPException(status_code=400, detail=f"Insufficient balance. Have ${user['balance']:.2f}")
        try:
            shares = shares_for_cost(q_yes, q_no, payload.side, budget, b)
        except (OverflowError, ValueError):
            raise HTTPException(status_code=400, detail="Amount too large")
        if shares <= 0.001:
            raise HTTPException(status_code=400, detail="Budget too small for any shares")
        try:
            cost = trade_cost(q_yes, q_no, payload.side, shares, b)
        except (OverflowError, ValueError):
            raise HTTPException(status_code=400, detail="Amount too large")
    else:
        shares = min(payload.amount, MAX_SHARES)
        try:
            cost = trade_cost(q_yes, q_no, payload.side, shares, b)
        except (OverflowError, ValueError):
            raise HTTPException(status_code=400, detail="Amount too large")

    if user["balance"] < cost:
        raise HTTPException(status_code=400, detail=f"Insufficient balance. Need ${cost:.2f}, have ${user['balance']:.2f}")

    # update market quantities
    if payload.side == "YES":
        new_q_yes = q_yes + shares
        new_q_no = q_no
    else:
        new_q_yes = q_yes
        new_q_no = q_no + shares

    avg_price = cost / shares if shares else 0
    snap = market_snapshot(new_q_yes, new_q_no, b)

    await db.markets.update_one(
        {"id": payload.market_id},
        {"$set": {
            "q_yes": new_q_yes,
            "q_no": new_q_no,
            "yes_price": snap["yes_price"],
            "no_price": snap["no_price"],
        }, "$inc": {"volume": cost, "trades_count": 1}},
    )
    # deduct user balance
    await db.users.update_one({"id": user["id"]}, {"$inc": {"balance": -cost}})

    # update/insert position
    pos = await db.positions.find_one({"user_id": user["id"], "market_id": payload.market_id, "side": payload.side}, {"_id": 0})
    if pos:
        total_shares = pos["shares"] + shares
        total_cost_basis = pos["shares"] * pos["avg_price"] + cost
        new_avg = total_cost_basis / total_shares
        await db.positions.update_one(
            {"id": pos["id"]},
            {"$set": {"shares": total_shares, "avg_price": new_avg, "updated_at": datetime.now(timezone.utc).isoformat()}},
        )
    else:
        await db.positions.insert_one({
            "id": str(uuid.uuid4()),
            "user_id": user["id"],
            "market_id": payload.market_id,
            "side": payload.side,
            "shares": shares,
            "avg_price": avg_price,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

    trade_doc = {
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "username": user.get("username", ""),
        "market_id": payload.market_id,
        "side": payload.side,
        "shares": round(shares, 4),
        "cost": round(cost, 2),
        "avg_price": round(avg_price, 4),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    await db.trades.insert_one(trade_doc)
    trade_doc.pop("_id", None)
    await db.price_history.insert_one({
        "market_id": payload.market_id,
        "yes_price": snap["yes_price"],
        "no_price": snap["no_price"],
        "timestamp": trade_doc["timestamp"],
    })

    # broadcast live tick over websocket
    try:
        from websocket_manager import manager
        await manager.broadcast({
            "type": "market_update",
            "market_id": payload.market_id,
            "yes_price": snap["yes_price"],
            "no_price": snap["no_price"],
            "last_side": payload.side,
            "last_shares": round(shares, 2),
        })
    except Exception:
        pass

    return {
        "trade": {k: v for k, v in trade_doc.items() if k != "user_id"},
        "market": {"yes_price": snap["yes_price"], "no_price": snap["no_price"]},
        "new_balance": round(user["balance"] - cost, 2),
    }


@router.post("/trade/quote")
async def trade_quote(payload: TradeIn, user: dict = Depends(get_current_user)):
    """Preview cost/shares without executing."""
    from server import db
    market = await db.markets.find_one({"id": payload.market_id}, {"_id": 0})
    if not market:
        raise HTTPException(status_code=404, detail="Market not found")
    b = market.get("liquidity", DEFAULT_LIQUIDITY)
    q_yes, q_no = market["q_yes"], market["q_no"]
    MAX_CASH = 1_000_000.0
    MAX_SHARES = 100_000.0
    try:
        if payload.mode == "cash":
            budget = min(payload.amount, MAX_CASH)
            shares = shares_for_cost(q_yes, q_no, payload.side, budget, b)
            cost = trade_cost(q_yes, q_no, payload.side, shares, b)
        else:
            shares = min(payload.amount, MAX_SHARES)
            cost = trade_cost(q_yes, q_no, payload.side, shares, b)
    except (OverflowError, ValueError):
        raise HTTPException(status_code=400, detail="Amount too large")
    payout = shares  # each share pays $1 if correct outcome
    return {
        "shares": round(shares, 4),
        "cost": round(cost, 2),
        "avg_price": round(cost / shares, 4) if shares else 0,
        "potential_payout": round(payout, 2),
        "potential_profit": round(payout - cost, 2),
    }


# ---------- Positions ----------
@router.get("/positions")
async def my_positions(user: dict = Depends(get_current_user)):
    from server import db
    cursor = db.positions.find({"user_id": user["id"], "shares": {"$gt": 0}}, {"_id": 0})
    positions = []
    async for p in cursor:
        market = await db.markets.find_one({"id": p["market_id"]}, {"_id": 0})
        if not market:
            continue
        current_price = market["yes_price"] if p["side"] == "YES" else market["no_price"]
        value = p["shares"] * current_price
        cost_basis = p["shares"] * p["avg_price"]
        pnl = value - cost_basis
        pnl_pct = (pnl / cost_basis * 100) if cost_basis else 0
        positions.append({
            **p,
            "current_price": round(current_price, 4),
            "value": round(value, 2),
            "cost_basis": round(cost_basis, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            "market_question": market["question"],
            "market_icon": market.get("icon", "●"),
            "market_status": market.get("status", "open"),
            "market_outcome": market.get("outcome"),
        })
    return {"positions": positions}


@router.post("/positions/{position_id}/close")
async def close_position(position_id: str, user: dict = Depends(get_current_user)):
    """Sell entire position at current market price."""
    from server import db
    pos = await db.positions.find_one({"id": position_id, "user_id": user["id"]}, {"_id": 0})
    if not pos or pos["shares"] <= 0:
        raise HTTPException(status_code=404, detail="Position not found")
    market = await db.markets.find_one({"id": pos["market_id"]}, {"_id": 0})
    if not market:
        raise HTTPException(status_code=404, detail="Market not found")

    b = market.get("liquidity", DEFAULT_LIQUIDITY)
    q_yes, q_no = market["q_yes"], market["q_no"]
    shares = pos["shares"]
    # selling YES = adding shares back (reverse); simpler: proceeds = shares * current_price
    current_price = market["yes_price"] if pos["side"] == "YES" else market["no_price"]
    proceeds = shares * current_price

    # reduce q on that side (cap at 0)
    if pos["side"] == "YES":
        new_q_yes = max(0.0, q_yes - shares)
        new_q_no = q_no
    else:
        new_q_yes = q_yes
        new_q_no = max(0.0, q_no - shares)
    from pricing import market_snapshot as snap_fn
    snap = snap_fn(new_q_yes, new_q_no, b)

    await db.markets.update_one(
        {"id": market["id"]},
        {"$set": {"q_yes": new_q_yes, "q_no": new_q_no, "yes_price": snap["yes_price"], "no_price": snap["no_price"]},
         "$inc": {"volume": proceeds, "trades_count": 1}},
    )
    await db.users.update_one({"id": user["id"]}, {"$inc": {"balance": proceeds}})
    await db.positions.update_one({"id": pos["id"]}, {"$set": {"shares": 0, "updated_at": datetime.now(timezone.utc).isoformat()}})
    await db.trades.insert_one({
        "id": str(uuid.uuid4()),
        "user_id": user["id"],
        "username": user.get("username", ""),
        "market_id": market["id"],
        "side": f"SELL_{pos['side']}",
        "shares": round(shares, 4),
        "cost": round(-proceeds, 2),  # negative cost = proceeds
        "avg_price": round(current_price, 4),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    return {"proceeds": round(proceeds, 2), "new_balance_delta": round(proceeds, 2)}


@router.get("/trades/recent")
async def recent_trades_global(limit: int = 20):
    from server import db
    cursor = db.trades.find({}, {"_id": 0, "user_id": 0}).sort("timestamp", -1).limit(limit)
    trades = [t async for t in cursor]
    return {"trades": trades}


@router.get("/leaderboard")
async def leaderboard(limit: int = 10):
    from server import db
    pipeline = [
        {"$sort": {"balance": -1}},
        {"$limit": limit},
        {"$project": {"_id": 0, "username": 1, "balance": 1, "id": 1}},
    ]
    users = [u async for u in db.users.aggregate(pipeline)]
    return {"users": users}
