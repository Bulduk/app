"""Live scores service — pulls in-progress & recently completed sports scores
from The Odds API /scores endpoint (uses the same odds_api_key as the odds feed).

Cached 30 seconds to keep API usage low.
"""
import os
import asyncio
import logging
import time
import aiohttp

logger = logging.getLogger(__name__)

_cache = {"data": [], "ts": 0}
_CACHE_TTL = 30  # seconds

SCORES_SPORTS = [
    "soccer_epl",
    "soccer_uefa_champs_league",
    "soccer_turkey_super_league",
    "basketball_nba",
    "americanfootball_nfl",
    "icehockey_nhl",
    "baseball_mlb",
]


async def _fetch_sport_scores(session: aiohttp.ClientSession, sport_key: str, api_key: str):
    url = f"https://api.the-odds-api.com/v4/sports/{sport_key}/scores"
    params = {"apiKey": api_key, "daysFrom": 1}
    try:
        async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                return []
            return await r.json()
    except Exception as e:
        logger.warning(f"scores fetch {sport_key}: {e}")
        return []


async def get_live_scores(db) -> list:
    now = time.time()
    if now - _cache["ts"] < _CACHE_TTL and _cache["data"]:
        return _cache["data"]

    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}
    api_key = cfg.get("odds_api_key") or os.environ.get("ODDS_API_KEY", "")
    if not api_key:
        _cache["data"] = []
        _cache["ts"] = now
        return []

    scores = []
    async with aiohttp.ClientSession() as session:
        for sk in SCORES_SPORTS:
            events = await _fetch_sport_scores(session, sk, api_key)
            for ev in events[:8]:
                home = ev.get("home_team", "")
                away = ev.get("away_team", "")
                sc = ev.get("scores") or []
                home_s = next((x.get("score") for x in sc if x.get("name") == home), None)
                away_s = next((x.get("score") for x in sc if x.get("name") == away), None)
                scores.append({
                    "sport": sk,
                    "home": home,
                    "away": away,
                    "home_score": home_s,
                    "away_score": away_s,
                    "completed": ev.get("completed", False),
                    "starts_at": ev.get("commence_time"),
                })
    _cache["data"] = scores
    _cache["ts"] = now
    return scores
