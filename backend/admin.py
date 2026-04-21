"""Admin panel API: config/keys, market management, market resolution."""
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional

from auth import require_admin
from pricing import market_snapshot, DEFAULT_LIQUIDITY
from odds_service import sync_odds_api, seed_demo_markets, implied_to_quantities

router = APIRouter(prefix="/api/admin", tags=["admin"])


class ConfigIn(BaseModel):
    odds_api_key: Optional[str] = None
    stripe_enabled: Optional[bool] = None
    stripe_api_key: Optional[str] = None
    stripe_publishable_key: Optional[str] = None
    stripe_webhook_secret: Optional[str] = None
    ai_enabled: Optional[bool] = None
    walletconnect_project_id: Optional[str] = None
    polygon_rpc_url: Optional[str] = None
    base_rpc_url: Optional[str] = None
    solana_rpc_url: Optional[str] = None
    live_scores_api_key: Optional[str] = None
    live_scores_provider: Optional[str] = None  # odds | api-football | livescore


class ManualMarketIn(BaseModel):
    category: str
    league: str
    icon: str = "●"
    question: str
    home_team: str
    away_team: str
    starts_at: str  # ISO datetime
    initial_yes_probability: float = Field(ge=0.02, le=0.98, default=0.5)


class ResolveIn(BaseModel):
    outcome: str = Field(pattern="^(YES|NO)$")


@router.get("/config")
async def get_admin_config(admin=Depends(require_admin)):
    from server import db
    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}

    def mask(s):
        if not s:
            return ""
        if len(s) < 8:
            return "••••"
        return s[:4] + "••••" + s[-4:]

    fields = [
        "odds_api_key", "stripe_api_key", "stripe_publishable_key", "stripe_webhook_secret",
        "walletconnect_project_id", "polygon_rpc_url", "base_rpc_url", "solana_rpc_url",
        "live_scores_api_key",
    ]
    out = {
        "stripe_enabled": cfg.get("stripe_enabled", False),
        "ai_enabled": cfg.get("ai_enabled", True),
        "live_scores_provider": cfg.get("live_scores_provider", "odds"),
    }
    for f in fields:
        out[f + "_masked"] = mask(cfg.get(f, ""))
        out[f + "_set"] = bool(cfg.get(f))
    return out


@router.post("/config")
async def update_admin_config(payload: ConfigIn, admin=Depends(require_admin)):
    from server import db
    update = {k: v for k, v in payload.model_dump(exclude_none=True).items()}
    if not update:
        raise HTTPException(status_code=400, detail="No fields to update")
    await db.config.update_one({"_id": "singleton"}, {"$set": update}, upsert=True)
    return {"ok": True, "updated": list(update.keys())}


@router.post("/sync-odds")
async def trigger_sync(admin=Depends(require_admin)):
    from server import db
    created = await sync_odds_api(db)
    return {"ok": True, "new_markets": created}


@router.post("/seed-demo")
async def trigger_seed(admin=Depends(require_admin)):
    from server import db
    created = await seed_demo_markets(db)
    return {"ok": True, "new_markets": created}


@router.post("/markets")
async def create_manual_market(payload: ManualMarketIn, admin=Depends(require_admin)):
    from server import db
    q_yes, q_no = implied_to_quantities(payload.initial_yes_probability)
    now = datetime.now(timezone.utc).isoformat()
    market = {
        "id": str(uuid.uuid4()),
        "external_id": f"manual-{uuid.uuid4().hex[:8]}",
        "sport_key": f"manual_{payload.category.lower()}",
        "category": payload.category,
        "league": payload.league,
        "icon": payload.icon,
        "question": payload.question,
        "home_team": payload.home_team,
        "away_team": payload.away_team,
        "starts_at": payload.starts_at,
        "status": "open",
        "outcome": None,
        "q_yes": q_yes,
        "q_no": q_no,
        "liquidity": DEFAULT_LIQUIDITY,
        "volume": 0.0,
        "trades_count": 0,
        "created_at": now,
    }
    snap = market_snapshot(q_yes, q_no)
    market["yes_price"] = snap["yes_price"]
    market["no_price"] = snap["no_price"]
    await db.markets.insert_one(market)
    await db.price_history.insert_one({
        "market_id": market["id"],
        "yes_price": snap["yes_price"],
        "no_price": snap["no_price"],
        "timestamp": now,
    })
    return {"ok": True, "market_id": market["id"]}


@router.post("/markets/{market_id}/resolve")
async def resolve_market(market_id: str, payload: ResolveIn, admin=Depends(require_admin)):
    from server import db
    market = await db.markets.find_one({"id": market_id}, {"_id": 0})
    if not market:
        raise HTTPException(status_code=404, detail="Market not found")
    if market.get("status") == "resolved":
        raise HTTPException(status_code=400, detail="Already resolved")

    # payout: each share of winning side pays $1
    cursor = db.positions.find({"market_id": market_id, "shares": {"$gt": 0}}, {"_id": 0})
    paid_count = 0
    total_payout = 0.0
    async for pos in cursor:
        if pos["side"] == payload.outcome:
            payout = pos["shares"] * 1.0
            await db.users.update_one({"id": pos["user_id"]}, {"$inc": {"balance": payout}})
            total_payout += payout
            paid_count += 1
        await db.positions.update_one(
            {"id": pos["id"]},
            {"$set": {"shares": 0, "resolved_outcome": payload.outcome,
                      "updated_at": datetime.now(timezone.utc).isoformat()}},
        )

    await db.markets.update_one(
        {"id": market_id},
        {"$set": {"status": "resolved", "outcome": payload.outcome,
                  "resolved_at": datetime.now(timezone.utc).isoformat()}},
    )
    return {"ok": True, "winners_paid": paid_count, "total_payout": round(total_payout, 2)}


@router.get("/stats")
async def admin_stats(admin=Depends(require_admin)):
    from server import db
    users = await db.users.count_documents({})
    markets_open = await db.markets.count_documents({"status": "open"})
    markets_resolved = await db.markets.count_documents({"status": "resolved"})
    trades = await db.trades.count_documents({})
    pipeline = [{"$group": {"_id": None, "total_volume": {"$sum": "$volume"}}}]
    vol_agg = [v async for v in db.markets.aggregate(pipeline)]
    total_volume = vol_agg[0]["total_volume"] if vol_agg else 0
    return {
        "users": users,
        "markets_open": markets_open,
        "markets_resolved": markets_resolved,
        "trades": trades,
        "total_volume": round(total_volume, 2),
    }
