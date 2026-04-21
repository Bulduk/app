"""On-demand crypto deposit refresh.

For each chain with an admin-configured RPC URL, queries the user's deposit
address balance (native token) and credits delta to user.balance using a
configurable USD conversion rate. Stores per-chain `last_known_balance` to
ensure idempotent crediting.

Native token rates (admin will refine; safe defaults for demo):
- Polygon (MATIC): $0.70
- Base (ETH):     $3500.00
- Solana (SOL):   $200.00
"""
import os
import logging
import aiohttp
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

NATIVE_RATES = {"polygon": 0.70, "base": 3500.0, "solana": 200.0}


async def _evm_balance(rpc_url: str, address: str) -> float:
    """Returns native token balance in whole units (e.g. 1.5 MATIC)."""
    payload = {
        "jsonrpc": "2.0", "id": 1, "method": "eth_getBalance",
        "params": [address, "latest"],
    }
    async with aiohttp.ClientSession() as s:
        async with s.post(rpc_url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as r:
            data = await r.json()
            wei_hex = data.get("result", "0x0")
            wei = int(wei_hex, 16)
            return wei / 1e18


async def _solana_balance(rpc_url: str, address: str) -> float:
    """Returns SOL balance in whole units."""
    payload = {
        "jsonrpc": "2.0", "id": 1, "method": "getBalance",
        "params": [address],
    }
    async with aiohttp.ClientSession() as s:
        async with s.post(rpc_url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as r:
            data = await r.json()
            lamports = data.get("result", {}).get("value", 0)
            return lamports / 1e9


async def refresh_user_deposits(db, user: dict) -> dict:
    """Check each chain RPC; credit USD delta for new native deposits."""
    cfg = await db.config.find_one({"_id": "singleton"}, {"_id": 0}) or {}
    wallets = user.get("wallets", {}) or {}
    last_known = (user.get("last_known_chain_balance") or {}).copy()
    total_credited = 0.0
    details = []

    chain_rpcs = {
        "polygon": cfg.get("polygon_rpc_url", "") or os.environ.get("POLYGON_RPC_URL", ""),
        "base":    cfg.get("base_rpc_url", "")    or os.environ.get("BASE_RPC_URL", ""),
        "solana":  cfg.get("solana_rpc_url", "")  or os.environ.get("SOLANA_RPC_URL", ""),
    }

    for chain, rpc in chain_rpcs.items():
        w = wallets.get(chain)
        if not (rpc and w and w.get("address")):
            details.append({"chain": chain, "skipped": True, "reason": "rpc_or_address_missing"})
            continue
        try:
            if chain == "solana":
                bal = await _solana_balance(rpc, w["address"])
            else:
                bal = await _evm_balance(rpc, w["address"])
        except Exception as e:
            details.append({"chain": chain, "skipped": True, "reason": f"rpc_error: {e}"})
            continue

        prev = float(last_known.get(chain, 0.0))
        delta_native = max(0.0, bal - prev)
        usd = delta_native * NATIVE_RATES.get(chain, 0.0)
        if usd > 0.01:
            await db.users.update_one({"id": user["id"]}, {"$inc": {"balance": usd}})
            await db.deposit_history.insert_one({
                "user_id": user["id"],
                "chain": chain,
                "address": w["address"],
                "native_amount": delta_native,
                "usd_credited": round(usd, 4),
                "rate_used": NATIVE_RATES.get(chain, 0.0),
                "balance_before": prev,
                "balance_after": bal,
                "credited_at": datetime.now(timezone.utc).isoformat(),
            })
            total_credited += usd
        last_known[chain] = bal
        details.append({
            "chain": chain,
            "balance_native": bal,
            "delta_native": delta_native,
            "usd_credited": round(usd, 4),
        })

    await db.users.update_one(
        {"id": user["id"]},
        {"$set": {"last_known_chain_balance": last_known,
                  "last_deposit_check_at": datetime.now(timezone.utc).isoformat()}},
    )
    return {"total_credited_usd": round(total_credited, 2), "details": details}
