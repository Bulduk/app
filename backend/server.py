"""BetYes — Sports Prediction Market backend (FastAPI + MongoDB)."""
from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

import os
import asyncio
import logging
from fastapi import FastAPI, APIRouter, Depends
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient

from auth import router as auth_router, seed_admin, get_current_user
from markets import router as markets_router
from admin import router as admin_router
from odds_service import seed_demo_markets, background_sync_loop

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
    }


@api_router.get("/public/config")
async def public_config():
    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}
    return {
        "stripe_enabled": bool(cfg.get("stripe_enabled", False)),
        "ai_enabled": bool(cfg.get("ai_enabled", True)),
        "has_odds_api_key": bool(cfg.get("odds_api_key") or os.environ.get("ODDS_API_KEY")),
    }


app.include_router(api_router)
app.include_router(auth_router)
app.include_router(markets_router)
app.include_router(admin_router)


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

    # start background sync loop
    asyncio.create_task(background_sync_loop(db, interval_seconds=120))
    logger.info("BetYes API started")


@app.on_event("shutdown")
async def on_shutdown():
    client.close()
