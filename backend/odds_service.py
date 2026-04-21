"""The Odds API integration + demo-seed fallback for sports markets.

Fetches upcoming events + latest consensus odds, converts American odds to
implied YES probability, and creates/updates markets in MongoDB.

If no ODDS_API_KEY configured, seeds rich demo markets so the UI is populated.
"""
import os
import asyncio
import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

import aiohttp

from pricing import DEFAULT_LIQUIDITY, market_snapshot

logger = logging.getLogger(__name__)

ODDS_API_BASE = "https://api.the-odds-api.com/v4"

# Sports we care about. Each tuple: (key, display_name, category, emoji_icon)
SPORTS = [
    ("soccer_epl", "Premier League", "Soccer", "⚽"),
    ("soccer_uefa_champs_league", "Champions League", "Soccer", "⚽"),
    ("soccer_turkey_super_league", "Süper Lig", "Soccer", "⚽"),
    ("basketball_nba", "NBA", "Basketball", "🏀"),
    ("americanfootball_nfl", "NFL", "NFL", "🏈"),
    ("icehockey_nhl", "NHL", "NHL", "🏒"),
    ("baseball_mlb", "MLB", "MLB", "⚾"),
    ("mma_mixed_martial_arts", "MMA", "MMA", "🥊"),
    ("tennis_atp_french_open", "Tennis ATP", "Tennis", "🎾"),
]


def american_to_implied(american: int) -> float:
    if american is None:
        return 0.5
    if american > 0:
        return 100.0 / (american + 100.0)
    return (-american) / ((-american) + 100.0)


def implied_to_quantities(p_yes: float, b: float = DEFAULT_LIQUIDITY) -> tuple:
    """Solve for q_yes, q_no such that LMSR yields given p_yes (with q_no = 0)."""
    import math
    p_yes = max(0.02, min(0.98, p_yes))
    # p_yes = exp(qy/b)/(exp(qy/b)+1) when q_no=0  => qy = b*ln(p/(1-p))
    qy = b * math.log(p_yes / (1.0 - p_yes))
    if qy >= 0:
        return qy, 0.0
    return 0.0, -qy


async def get_config(db) -> dict:
    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0})
    if not cfg:
        cfg = {
            "odds_api_key": os.environ.get("ODDS_API_KEY", ""),
            "stripe_enabled": False,
            "stripe_api_key": os.environ.get("STRIPE_API_KEY", ""),
            "ai_enabled": True,
        }
        await db.config.update_one({"_id": "singleton"}, {"$set": cfg}, upsert=True)
    return cfg


async def fetch_odds_for_sport(session: aiohttp.ClientSession, sport_key: str, api_key: str):
    url = f"{ODDS_API_BASE}/sports/{sport_key}/odds"
    params = {
        "apiKey": api_key,
        "regions": "us,eu",
        "markets": "h2h",
        "oddsFormat": "american",
        "dateFormat": "iso",
    }
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            if resp.status != 200:
                logger.warning(f"Odds API {sport_key} status {resp.status}")
                return []
            return await resp.json()
    except Exception as e:
        logger.warning(f"Odds fetch failed {sport_key}: {e}")
        return []


async def sync_odds_api(db) -> int:
    cfg = await get_config(db)
    api_key = cfg.get("odds_api_key") or os.environ.get("ODDS_API_KEY", "")
    if not api_key:
        logger.info("No ODDS_API_KEY configured; skipping live odds sync")
        return 0

    created = 0
    async with aiohttp.ClientSession() as session:
        for sport_key, display, category, emoji in SPORTS:
            events = await fetch_odds_for_sport(session, sport_key, api_key)
            for ev in events[:10]:  # cap per sport to stay within quota
                event_id = ev.get("id")
                if not event_id:
                    continue
                home = ev.get("home_team", "")
                away = ev.get("away_team", "")
                commence = ev.get("commence_time")
                # aggregate consensus from bookmakers
                probs = []
                for bk in ev.get("bookmakers", [])[:5]:
                    for mkt in bk.get("markets", []):
                        if mkt.get("key") != "h2h":
                            continue
                        home_odds = next((o.get("price") for o in mkt.get("outcomes", []) if o.get("name") == home), None)
                        if home_odds is not None:
                            probs.append(american_to_implied(home_odds))
                if not probs:
                    continue
                p_home = sum(probs) / len(probs)
                q_yes, q_no = implied_to_quantities(p_home)

                question = f"{home} will beat {away}?"
                existing = await db.markets.find_one({"external_id": event_id}, {"_id": 0})
                if existing:
                    # Just refresh starts_at and league/category, don't overwrite quantities
                    await db.markets.update_one(
                        {"external_id": event_id},
                        {"$set": {"starts_at": commence, "league": display, "category": category}},
                    )
                    continue
                market = {
                    "id": str(uuid.uuid4()),
                    "external_id": event_id,
                    "sport_key": sport_key,
                    "category": category,
                    "league": display,
                    "icon": emoji,
                    "question": question,
                    "home_team": home,
                    "away_team": away,
                    "starts_at": commence,
                    "status": "open",  # open | closed | resolved
                    "outcome": None,
                    "q_yes": q_yes,
                    "q_no": q_no,
                    "liquidity": DEFAULT_LIQUIDITY,
                    "volume": 0.0,
                    "trades_count": 0,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                snap = market_snapshot(q_yes, q_no)
                market.update({"yes_price": snap["yes_price"], "no_price": snap["no_price"]})
                await db.markets.insert_one(market)
                # seed initial price history
                await db.price_history.insert_one({
                    "market_id": market["id"],
                    "yes_price": snap["yes_price"],
                    "no_price": snap["no_price"],
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
                created += 1
    return created


DEMO_MARKETS = [
    ("Manchester City will beat Arsenal?", "Manchester City", "Arsenal", "Premier League", "Soccer", "⚽", 0.58, 6),
    ("Real Madrid will beat Bayern Munich?", "Real Madrid", "Bayern Munich", "Champions League", "Soccer", "⚽", 0.52, 12),
    ("Galatasaray will beat Fenerbahçe?", "Galatasaray", "Fenerbahçe", "Süper Lig", "Soccer", "⚽", 0.55, 4),
    ("Lakers will beat Celtics?", "Los Angeles Lakers", "Boston Celtics", "NBA", "Basketball", "🏀", 0.43, 2),
    ("Warriors will beat Nuggets?", "Golden State Warriors", "Denver Nuggets", "NBA", "Basketball", "🏀", 0.48, 8),
    ("Chiefs will beat Bills?", "Kansas City Chiefs", "Buffalo Bills", "NFL", "NFL", "🏈", 0.56, 24),
    ("49ers will beat Cowboys?", "San Francisco 49ers", "Dallas Cowboys", "NFL", "NFL", "🏈", 0.62, 36),
    ("Maple Leafs will beat Rangers?", "Toronto Maple Leafs", "New York Rangers", "NHL", "NHL", "🏒", 0.49, 10),
    ("Dodgers will beat Yankees?", "Los Angeles Dodgers", "New York Yankees", "MLB", "MLB", "⚾", 0.51, 18),
    ("Alcaraz will beat Djokovic?", "Carlos Alcaraz", "Novak Djokovic", "ATP Masters", "Tennis", "🎾", 0.53, 5),
    ("Jon Jones will defend title?", "Jon Jones", "Stipe Miocic", "UFC 312", "MMA", "🥊", 0.72, 72),
    ("Barcelona will beat PSG?", "FC Barcelona", "Paris Saint-Germain", "Champions League", "Soccer", "⚽", 0.47, 48),
]


async def seed_demo_markets(db):
    """Only seed if markets collection is empty."""
    count = await db.markets.count_documents({})
    if count > 0:
        return 0
    created = 0
    now = datetime.now(timezone.utc)
    for i, (q, home, away, league, category, icon, p_yes, hours_ahead) in enumerate(DEMO_MARKETS):
        q_yes, q_no = implied_to_quantities(p_yes)
        starts = (now + timedelta(hours=hours_ahead)).isoformat()
        market = {
            "id": str(uuid.uuid4()),
            "external_id": f"demo-{i}",
            "sport_key": f"demo_{category.lower()}",
            "category": category,
            "league": league,
            "icon": icon,
            "question": q,
            "home_team": home,
            "away_team": away,
            "starts_at": starts,
            "status": "open",
            "outcome": None,
            "q_yes": q_yes,
            "q_no": q_no,
            "liquidity": DEFAULT_LIQUIDITY,
            "volume": 0.0,
            "trades_count": 0,
            "created_at": now.isoformat(),
        }
        snap = market_snapshot(q_yes, q_no)
        market.update({"yes_price": snap["yes_price"], "no_price": snap["no_price"]})
        await db.markets.insert_one(market)
        # seed some price history points
        import random
        base = snap["yes_price"]
        for k in range(30):
            t = now - timedelta(minutes=(30 - k) * 2)
            jitter = (random.random() - 0.5) * 0.04
            pv = max(0.02, min(0.98, base + jitter))
            await db.price_history.insert_one({
                "market_id": market["id"],
                "yes_price": round(pv, 4),
                "no_price": round(1 - pv, 4),
                "timestamp": t.isoformat(),
            })
        created += 1
    return created


async def background_sync_loop(db, interval_seconds: int = 120):
    """Periodically refresh live odds and add price history ticks for all open markets."""
    while True:
        try:
            await sync_odds_api(db)
            # add a price history tick for every open market using current snapshot
            now_iso = datetime.now(timezone.utc).isoformat()
            async for m in db.markets.find({"status": "open"}, {"_id": 0, "id": 1, "q_yes": 1, "q_no": 1, "liquidity": 1}):
                snap = market_snapshot(m["q_yes"], m["q_no"], m.get("liquidity", DEFAULT_LIQUIDITY))
                await db.price_history.insert_one({
                    "market_id": m["id"],
                    "yes_price": snap["yes_price"],
                    "no_price": snap["no_price"],
                    "timestamp": now_iso,
                })
        except Exception as e:
            logger.error(f"Sync loop error: {e}")
        await asyncio.sleep(interval_seconds)
