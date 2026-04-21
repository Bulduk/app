"""Iteration 3 — new feature tests.
Covers: admin/public config expansion, live scores, limit orders,
stop-loss, orders list/cancel, auto-fire, WebSocket ticks, rate limit.
"""
import os
import uuid
import time
import json
import asyncio
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://sports-betting-yesno.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"
WS_BASE = BASE_URL.replace("https://", "wss://").replace("http://", "ws://") + "/api/ws/ticks"

ADMIN_EMAIL = "admin@betyes.com"
ADMIN_PASS = "Admin123!"


def new_user_payload():
    uid = uuid.uuid4().hex[:8]
    return {"email": f"TEST_it3_{uid}@example.com", "password": "Test123!", "username": f"it3_{uid}"}


@pytest.fixture(scope="module")
def user_session():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{API}/auth/register", json=new_user_payload(), timeout=15)
    assert r.status_code == 200, r.text
    return s


@pytest.fixture(scope="module")
def admin_session():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASS}, timeout=15)
    assert r.status_code == 200, r.text
    return s


# -------- public & admin config expansion --------
def test_public_config_has_walletconnect_and_chains():
    r = requests.get(f"{API}/public/config", timeout=10)
    assert r.status_code == 200
    d = r.json()
    assert "has_wallet_connect" in d
    assert "chains" in d
    assert set(d["chains"].keys()) >= {"polygon_rpc", "base_rpc", "solana_rpc"}
    for v in d["chains"].values():
        assert isinstance(v, bool)


def test_admin_config_exposes_all_new_fields(admin_session):
    r = admin_session.get(f"{API}/admin/config", timeout=10)
    assert r.status_code == 200
    d = r.json()
    new_keys = [
        "odds_api_key", "walletconnect_project_id", "polygon_rpc_url", "base_rpc_url",
        "solana_rpc_url", "stripe_api_key", "stripe_publishable_key",
        "stripe_webhook_secret", "live_scores_api_key",
    ]
    for k in new_keys:
        assert f"{k}_masked" in d, f"missing {k}_masked"
        assert f"{k}_set" in d, f"missing {k}_set"
        assert isinstance(d[f"{k}_set"], bool)
    assert "stripe_enabled" in d and "ai_enabled" in d and "live_scores_provider" in d


def test_admin_config_accepts_new_keys(admin_session):
    payload = {
        "walletconnect_project_id": "TEST_wc_abc1234567",
        "polygon_rpc_url": "https://polygon-rpc.test/xxxxxxxx",
        "base_rpc_url": "https://base.test/xxxxxxxx",
        "solana_rpc_url": "https://solana.test/xxxxxxxx",
        "live_scores_provider": "odds",
    }
    r = admin_session.post(f"{API}/admin/config", json=payload, timeout=10)
    assert r.status_code == 200, r.text
    # verify mask + set flags now true
    g = admin_session.get(f"{API}/admin/config", timeout=10).json()
    assert g["walletconnect_project_id_set"] is True
    assert g["polygon_rpc_url_set"] is True
    assert g["base_rpc_url_set"] is True
    assert g["solana_rpc_url_set"] is True
    # reflected in public/config
    pub = requests.get(f"{API}/public/config", timeout=10).json()
    assert pub["has_wallet_connect"] is True
    assert pub["chains"]["polygon_rpc"] is True
    assert pub["chains"]["base_rpc"] is True
    assert pub["chains"]["solana_rpc"] is True


def test_admin_config_unauth_forbidden():
    r = requests.get(f"{API}/admin/config", timeout=10)
    assert r.status_code == 401


# -------- live scores --------
def test_scores_live_empty_when_no_key():
    r = requests.get(f"{API}/scores/live", timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert "scores" in d and "count" in d
    assert isinstance(d["scores"], list)
    assert d["count"] == len(d["scores"])


# -------- helper --------
def _first_open_market():
    ms = requests.get(f"{API}/markets", timeout=10).json()["markets"]
    for m in ms:
        if m["status"] == "open":
            return m
    pytest.skip("no open market")


# -------- limit orders --------
def test_limit_order_insufficient_balance_returns_400(user_session):
    m = _first_open_market()
    r = user_session.post(f"{API}/orders/limit", json={
        "market_id": m["id"], "side": "YES", "trigger_price": 0.10, "budget": 999999
    }, timeout=10)
    assert r.status_code == 400


def test_create_limit_order_escrows_balance(user_session):
    m = _first_open_market()
    before = float(user_session.get(f"{API}/auth/me").json()["balance"])
    r = user_session.post(f"{API}/orders/limit", json={
        "market_id": m["id"], "side": "YES", "trigger_price": 0.10, "budget": 20
    }, timeout=10)
    assert r.status_code == 200, r.text
    order = r.json()
    assert order["type"] == "limit_buy"
    assert order["status"] == "active"
    assert order["budget"] == 20
    after = float(user_session.get(f"{API}/auth/me").json()["balance"])
    assert round(before - after, 2) == 20.0


def test_list_orders_returns_user_orders(user_session):
    r = user_session.get(f"{API}/orders", timeout=10)
    assert r.status_code == 200
    d = r.json()
    assert "orders" in d and isinstance(d["orders"], list)
    # must include at least our earlier created limit order
    assert any(o["type"] == "limit_buy" for o in d["orders"])


def test_cancel_limit_order_refunds_escrow(user_session):
    m = _first_open_market()
    before = float(user_session.get(f"{API}/auth/me").json()["balance"])
    r = user_session.post(f"{API}/orders/limit", json={
        "market_id": m["id"], "side": "NO", "trigger_price": 0.05, "budget": 15
    }, timeout=10)
    assert r.status_code == 200
    oid = r.json()["id"]
    after_create = float(user_session.get(f"{API}/auth/me").json()["balance"])
    assert round(before - after_create, 2) == 15.0

    rc = user_session.post(f"{API}/orders/{oid}/cancel", timeout=10)
    assert rc.status_code == 200
    final = float(user_session.get(f"{API}/auth/me").json()["balance"])
    assert round(final - after_create, 2) == 15.0

    # verify order marked cancelled
    lst = user_session.get(f"{API}/orders").json()["orders"]
    found = next(o for o in lst if o["id"] == oid)
    assert found["status"] == "cancelled"


def test_limit_order_auto_fires_when_price_triggered(admin_session, user_session):
    # Create a fresh market via admin seed at 0.5 — then limit YES @ trigger 0.99 -> fires immediately
    payload = {
        "category": "Soccer", "league": "TEST LIMIT", "icon": "⚽",
        "question": "TEST_ limit fire", "home_team": "A", "away_team": "B",
        "starts_at": "2030-01-01T00:00:00+00:00", "initial_yes_probability": 0.5,
    }
    rm = admin_session.post(f"{API}/admin/markets", json=payload, timeout=15)
    assert rm.status_code == 200
    mid = rm.json()["market_id"]

    r = user_session.post(f"{API}/orders/limit", json={
        "market_id": mid, "side": "YES", "trigger_price": 0.99, "budget": 10
    }, timeout=10)
    assert r.status_code == 200
    oid = r.json()["id"]

    # worker runs every 3s; give it ~6s
    fired = False
    for _ in range(10):
        time.sleep(1)
        lst = user_session.get(f"{API}/orders").json()["orders"]
        found = next((o for o in lst if o["id"] == oid), None)
        if found and found["status"] == "filled":
            fired = True
            assert found.get("filled_shares", 0) > 0
            assert found.get("filled_cost", 0) > 0
            break
    assert fired, "limit order never fired within 10s"

    # user should now have a YES position on this market
    pos = user_session.get(f"{API}/positions").json()["positions"]
    assert any(p["market_id"] == mid and p["side"] == "YES" and p["shares"] > 0 for p in pos)


# -------- stop-loss --------
def test_stop_loss_auto_fires(admin_session, user_session):
    # Fresh market
    payload = {
        "category": "Soccer", "league": "TEST SL", "icon": "⚽",
        "question": "TEST_ stop-loss fire", "home_team": "A", "away_team": "B",
        "starts_at": "2030-01-01T00:00:00+00:00", "initial_yes_probability": 0.5,
    }
    rm = admin_session.post(f"{API}/admin/markets", json=payload, timeout=15)
    assert rm.status_code == 200
    mid = rm.json()["market_id"]

    # Buy YES position
    tr = user_session.post(f"{API}/trade", json={
        "market_id": mid, "side": "YES", "mode": "cash", "amount": 15
    }, timeout=15)
    assert tr.status_code == 200, tr.text

    pos = [p for p in user_session.get(f"{API}/positions").json()["positions"]
           if p["market_id"] == mid and p["side"] == "YES"]
    assert pos, "position not created"
    pid = pos[0]["id"]

    # trigger at 0.99 -> current price always <= trigger -> fires immediately
    r = user_session.post(f"{API}/orders/stop-loss", json={
        "position_id": pid, "trigger_price": 0.99
    }, timeout=10)
    assert r.status_code == 200, r.text
    oid = r.json()["id"]

    fired = False
    for _ in range(10):
        time.sleep(1)
        lst = user_session.get(f"{API}/orders").json()["orders"]
        found = next((o for o in lst if o["id"] == oid), None)
        if found and found["status"] == "filled":
            fired = True
            break
    assert fired, "stop-loss never fired"

    # position shares -> 0: /api/positions filters {shares>0}, so it disappears from list
    pos2 = [p for p in user_session.get(f"{API}/positions").json()["positions"] if p["id"] == pid]
    assert pos2 == [], "position should have 0 shares and be filtered from /positions"


# -------- WebSocket ticks --------
@pytest.mark.asyncio
async def test_websocket_market_update_on_trade(user_session):
    import websockets
    m = _first_open_market()
    got = {"msg": None}

    async def _listen():
        try:
            async with websockets.connect(WS_BASE, open_timeout=5) as ws:
                # wait up to 5s for message after trade
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=6)
                    try:
                        data = json.loads(raw)
                    except Exception:
                        continue
                    if data.get("type") == "market_update":
                        got["msg"] = data
                        return
        except Exception as e:
            got["err"] = str(e)

    listener = asyncio.create_task(_listen())
    await asyncio.sleep(0.8)  # ensure socket is connected before trade
    # fire a trade (sync call via requests in threadpool)
    import functools
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, functools.partial(
        user_session.post, f"{API}/trade",
        json={"market_id": m["id"], "side": "YES", "mode": "cash", "amount": 5}, timeout=15,
    ))
    try:
        await asyncio.wait_for(listener, timeout=8)
    except asyncio.TimeoutError:
        listener.cancel()

    assert got.get("msg") is not None, f"no market_update received. err={got.get('err')}"
    assert got["msg"].get("market_id") == m["id"] or "market_id" in got["msg"]
    assert "yes_price" in got["msg"]
    assert "no_price" in got["msg"]


# -------- rate limit --------
def test_rate_limit_quote_31_requests_triggers_429():
    # Fresh user to avoid shared quota
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{API}/auth/register", json=new_user_payload(), timeout=15)
    assert r.status_code == 200
    m = _first_open_market()
    statuses = []
    for _ in range(35):
        rr = s.post(f"{API}/trade/quote", json={
            "market_id": m["id"], "side": "YES", "mode": "cash", "amount": 1
        }, timeout=10)
        statuses.append(rr.status_code)
    assert 429 in statuses, f"Expected at least one 429 in 35 rapid requests, got: {statuses}"
