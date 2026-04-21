"""Claude Sonnet 4.5 AI agent for market analysis, odds suggestions, and insights.

Uses Emergent Universal LLM Key via emergentintegrations.
"""
import os
import logging
from datetime import datetime, timezone
from typing import Optional

from emergentintegrations.llm.chat import LlmChat, UserMessage

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an elite sports trading analyst for BetYes — a Yes/No prediction market platform.
Given a sports match (home vs away team + league + implied probabilities), produce a sharp, data-focused analysis.

Rules:
- Be concise. Max 120 words total.
- Output exactly 3 sections with these exact markdown headers: "Signal", "Key Factors", "Verdict".
- "Signal": one-line trade call, format: "BUY YES @ X.XX" or "BUY NO @ X.XX" or "HOLD".
- "Key Factors": 3 bullet points (•) with concrete reasoning (form, injuries, matchup edges, pace, home advantage).
- "Verdict": one sentence confidence summary with edge % vs market price.
- Never use emojis. Never use disclaimers. Write like a pro trader, not a chatbot.
"""


async def analyze_market(market: dict) -> dict:
    api_key = os.environ.get("EMERGENT_LLM_KEY")
    if not api_key:
        return {"error": "AI not configured", "text": None}

    session_id = f"market-{market['id']}"
    chat = LlmChat(
        api_key=api_key,
        session_id=session_id,
        system_message=SYSTEM_PROMPT,
    ).with_model("anthropic", "claude-sonnet-4-5-20250929")

    prompt = (
        f"Match: {market['home_team']} vs {market['away_team']}\n"
        f"League: {market.get('league','')} ({market.get('category','')})\n"
        f"Question: {market['question']}\n"
        f"Current market: YES = {market['yes_price']:.2f} | NO = {market['no_price']:.2f}\n"
        f"Kickoff: {market.get('starts_at','TBD')}\n\n"
        f"Produce the trade analysis now."
    )
    try:
        response = await chat.send_message(UserMessage(text=prompt))
        return {
            "text": response,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "model": "claude-sonnet-4-5",
        }
    except Exception as e:
        logger.error(f"AI analysis failed: {e}")
        return {"error": str(e), "text": None}


async def get_or_generate_insight(db, market_id: str, force: bool = False) -> Optional[dict]:
    market = await db.markets.find_one({"id": market_id}, {"_id": 0})
    if not market:
        return None

    cached = await db.ai_insights.find_one({"market_id": market_id}, {"_id": 0})
    # cache for 10 min unless forced
    if cached and not force:
        gen = cached.get("generated_at")
        if gen:
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(gen.replace("Z",""))).total_seconds()
                if age < 600:
                    return cached
            except Exception:
                pass

    insight = await analyze_market(market)
    if insight.get("text"):
        doc = {
            "market_id": market_id,
            "text": insight["text"],
            "generated_at": insight["generated_at"],
            "model": insight["model"],
        }
        await db.ai_insights.update_one({"market_id": market_id}, {"$set": doc}, upsert=True)
        return doc
    return cached or insight
