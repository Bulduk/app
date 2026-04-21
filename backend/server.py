"""BetYes — Sports Prediction Market backend (FastAPI + MongoDB)."""
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

import os
import asyncio
import logging
from fastapi import FastAPI, APIRouter, Depends, WebSocket, WebSocketDisconnect, Request, HTTPException
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient

from auth import router as auth_router, seed_admin, get_current_user
from markets import router as markets_router
from admin import router as admin_router
from orders import router as orders_router, orders_worker_loop
from payments import router as payments_router
from odds_service import seed_demo_markets, background_sync_loop
from scores_service import get_live_scores
from deposit_listener import refresh_user_deposits
from websocket_manager import manager as ws_manager

# ---------- DB ----------
mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

# ---------- FastAPI ----------
app = FastAPI(title="BetYes API", version="1.0")

api_router = APIRouter(prefix="/api")


@api_router.get("/")
async def root():
    return {"name": "BetYes API", "status": "live"}


@api_router.get("/wallet")
async def my_wallet(user: dict = Depends(get_current_user)):
    from wallets import public_wallet_view
    return {
        "balance": float(user.get("balance", 0.0)),
        "wallets": public_wallet_view(user.get("wallets", {})),
        "last_deposit_check_at": user.get("last_deposit_check_at"),
    }


@api_router.post("/wallet/refresh")
async def refresh_wallet(user: dict = Depends(get_current_user)):
    """Pull latest on-chain balances and credit any new deposits."""
    result = await refresh_user_deposits(db, user)
    fresh = await db.users.find_one({"id": user["id"]}, {"_id": 0}) or user
    return {
        "credited_usd": result["total_credited_usd"],
        "balance": float(fresh.get("balance", 0.0)),
        "details": result["details"],
    }


@api_router.get("/wallet/deposits")
async def my_deposit_history(user: dict = Depends(get_current_user)):
    cursor = db.deposit_history.find({"user_id": user["id"]}, {"_id": 0}).sort("credited_at", -1).limit(30)
    items = [d async for d in cursor]
    return {"deposits": items}


@api_router.get("/scores/live")
async def scores_live():
    scores = await get_live_scores(db)
    return {"scores": scores, "count": len(scores)}


@api_router.get("/public/config")
async def public_config():
    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}
    return {
        "stripe_enabled": bool(cfg.get("stripe_enabled", False)),
        "ai_enabled": bool(cfg.get("ai_enabled", True)),
        "has_odds_api_key": bool(cfg.get("odds_api_key") or os.environ.get("ODDS_API_KEY")),
        "has_wallet_connect": bool(cfg.get("walletconnect_project_id")),
        "walletconnect_project_id": cfg.get("walletconnect_project_id", ""),
        "chains": {
            "polygon_rpc": bool(cfg.get("polygon_rpc_url")),
            "base_rpc": bool(cfg.get("base_rpc_url")),
            "solana_rpc": bool(cfg.get("solana_rpc_url")),
        },
    }


# ---------- WebSocket live ticks ----------
@app.websocket("/api/ws/ticks")
async def ws_ticks(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        while True:
            # keep-alive; ignore incoming messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)


# ---------- rate limiting (simple per-user in-memory) ----------
_rate_state: dict = {}

@app.middleware("http")
async def rate_limit_trades(request: Request, call_next):
    path = request.url.path
    if path in ("/api/trade", "/api/trade/quote", "/api/orders/limit", "/api/orders/stop-loss"):
        import time
        cookie = request.cookies.get("access_token", "")
        key = cookie[:32] or (request.client.host if request.client else "anon")
        now = time.time()
        win = _rate_state.setdefault(key, [])
        # drop expired
        _rate_state[key] = [t for t in win if now - t < 10]
        if len(_rate_state[key]) >= 30:  # 30 requests per 10s per user
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Slow down."})
        _rate_state[key].append(now)
    return await call_next(request)


app.include_router(api_router)
app.include_router(auth_router)
app.include_router(markets_router)
app.include_router(admin_router)
app.include_router(orders_router)
app.include_router(payments_router)


# CORS — allow any origin with credentials requires explicit origin list, so we
# set it permissive via env; default: echo request origin
cors_origins = os.environ.get("CORS_ORIGINS", "*").split(",")
if cors_origins == ["*"]:
    # For credentials (cookies) to work, browsers require explicit origins.
    # We use allow_origin_regex to accept all HTTPS origins (preview + production).
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=".*",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# ---------- Logging ----------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ---------- Startup ----------
@app.on_event("startup")
async def on_startup():
    try:
        await db.users.create_index("email", unique=True)
        await db.users.create_index("id", unique=True)
        await db.markets.create_index("id", unique=True)
        await db.markets.create_index("external_id")
        await db.markets.create_index("status")
        await db.markets.create_index("category")
        await db.positions.create_index([("user_id", 1), ("market_id", 1), ("side", 1)])
        await db.positions.create_index("id", unique=True)
        await db.trades.create_index([("market_id", 1), ("timestamp", -1)])
        await db.trades.create_index("id", unique=True)
        await db.price_history.create_index([("market_id", 1), ("timestamp", -1)])
        await db.login_attempts.create_index("identifier")
        await db.ai_insights.create_index("market_id", unique=True)
    except Exception as e:
        logger.warning(f"Index creation: {e}")

    await seed_admin(db)
    await seed_demo_markets(db)

    # start background workers (track for clean shutdown)
    app.state.bg_tasks = []
    app.state.bg_tasks.append(asyncio.create_task(background_sync_loop(db, interval_seconds=120)))
    app.state.bg_tasks.append(asyncio.create_task(orders_worker_loop(db, interval=3)))
    logger.info("BetYes API started")


@app.on_event("shutdown")
async def on_shutdown():
    for t in getattr(app.state, "bg_tasks", []):
        t.cancel()
    client.close()
