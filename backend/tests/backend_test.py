"""
BetYes backend regression tests.
Covers: auth, wallets, markets, trade quote/execute, positions, AI,
admin routes, brute-force lockout, public config.
"""
import os
import uuid
import time
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://sports-betting-yesno.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

ADMIN_EMAIL = "admin@betyes.com"
ADMIN_PASS = "Admin123!"


# ---------- helpers ----------
def new_user_payload():
    uid = uuid.uuid4().hex[:8]
    return {
        "email": f"TEST_user_{uid}@example.com",
        "password": "Test123!",
        "username": f"tester_{uid}",
    }


@pytest.fixture(scope="session")
def anon_session():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.fixture(scope="session")
def user_session():
    """Registered fresh user session with cookies."""
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    payload = new_user_payload()
    r = s.post(f"{API}/auth/register", json=payload, timeout=15)
    assert r.status_code == 200, r.text
    s._user_payload = payload
    s._user = r.json()
    return s


@pytest.fixture(scope="session")
def admin_session():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASS}, timeout=15)
    assert r.status_code == 200, f"Admin login failed: {r.text}"
    s._user = r.json()
    return s


# ---------- health / root ----------
def test_api_root(anon_session):
    r = anon_session.get(f"{API}/", timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert data.get("status") == "live"


def test_public_config(anon_session):
    r = anon_session.get(f"{API}/public/config", timeout=10)
    assert r.status_code == 200
    data = r.json()
    for k in ("stripe_enabled", "ai_enabled", "has_odds_api_key"):
        assert k in data
    # per spec: stripe disabled by default, odds key empty
    assert data["stripe_enabled"] is False
    assert data["has_odds_api_key"] is False


# ---------- auth flow ----------
def test_register_creates_user_with_wallets():
    s = requests.Session()
    payload = new_user_payload()
    r = s.post(f"{API}/auth/register", json=payload, timeout=15)
    assert r.status_code == 200, r.text
    u = r.json()
    assert u["email"] == payload["email"].lower()
    assert u["role"] == "user"
    assert float(u["balance"]) == 1000.0
    w = u["wallets"]
    for chain in ("polygon", "base", "solana"):
        assert chain in w and w[chain].get("address"), f"Missing wallet for {chain}"
        # ensure private key not leaked
        assert "private_key" not in w[chain]
        assert "encrypted" not in w[chain]
    # httpOnly cookies should be set
    cookie_names = {c.name for c in s.cookies}
    assert "access_token" in cookie_names
    assert "refresh_token" in cookie_names


def test_register_duplicate_email_rejected(user_session):
    r = requests.post(f"{API}/auth/register", json=user_session._user_payload, timeout=10)
    assert r.status_code == 400


def test_login_admin_and_me(admin_session):
    u = admin_session._user
    assert u["email"] == ADMIN_EMAIL
    assert u["role"] == "admin"
    r = admin_session.get(f"{API}/auth/me", timeout=10)
    assert r.status_code == 200
    assert r.json()["role"] == "admin"


def test_me_unauth():
    r = requests.get(f"{API}/auth/me", timeout=10)
    assert r.status_code == 401


def test_logout_clears_cookies():
    s = requests.Session()
    s.post(f"{API}/auth/register", json=new_user_payload(), timeout=10)
    assert "access_token" in {c.name for c in s.cookies}
    r = s.post(f"{API}/auth/logout", timeout=10)
    assert r.status_code == 200
    # After logout, /me should 401 (cookies cleared on server side via Set-Cookie delete)
    r2 = s.get(f"{API}/auth/me", timeout=10)
    assert r2.status_code == 401


def test_brute_force_lockout():
    s = requests.Session()
    fake_email = f"TEST_brute_{uuid.uuid4().hex[:8]}@example.com"
    # Register so email exists (not required, but mimics realistic case)
    s.post(f"{API}/auth/register", json={"email": fake_email, "password": "Correct123!"}, timeout=10)
    s2 = requests.Session()
    statuses = []
    for _ in range(6):
        r = s2.post(f"{API}/auth/login", json={"email": fake_email, "password": "WrongPass!"}, timeout=10)
        statuses.append(r.status_code)
    # at least the 6th (possibly earlier) should be 429
    assert 429 in statuses, f"Expected 429 in {statuses}"


# ---------- markets ----------
def test_list_markets(anon_session):
    r = anon_session.get(f"{API}/markets", timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert data["count"] >= 1
    assert len(data["markets"]) >= 1
    m = data["markets"][0]
    for k in ("id", "question", "yes_price", "no_price", "status", "category"):
        assert k in m


def test_categories(anon_session):
    r = anon_session.get(f"{API}/markets/categories", timeout=10)
    assert r.status_code == 200
    assert "categories" in r.json()


def test_market_detail_chart_trades_orderbook(anon_session):
    ml = anon_session.get(f"{API}/markets", timeout=10).json()["markets"]
    assert ml
    mid = ml[0]["id"]
    r1 = anon_session.get(f"{API}/markets/{mid}", timeout=10)
    assert r1.status_code == 200 and r1.json()["id"] == mid

    r2 = anon_session.get(f"{API}/markets/{mid}/chart", timeout=10)
    assert r2.status_code == 200 and "points" in r2.json()

    r3 = anon_session.get(f"{API}/markets/{mid}/trades", timeout=10)
    assert r3.status_code == 200 and "trades" in r3.json()

    r4 = anon_session.get(f"{API}/markets/{mid}/orderbook", timeout=10)
    assert r4.status_code == 200
    ob = r4.json()
    assert "yes_asks" in ob and "yes_bids" in ob


def test_market_not_found(anon_session):
    r = anon_session.get(f"{API}/markets/does-not-exist", timeout=10)
    assert r.status_code == 404


# ---------- trade quote / execute / positions ----------
def _first_open_market(sess):
    data = sess.get(f"{API}/markets", timeout=10).json()
    for m in data["markets"]:
        if m["status"] == "open":
            return m
    pytest.skip("No open market available")


def test_trade_quote_cash_and_shares(user_session):
    m = _first_open_market(user_session)
    q1 = user_session.post(f"{API}/trade/quote",
                           json={"market_id": m["id"], "side": "YES", "mode": "cash", "amount": 50},
                           timeout=10)
    assert q1.status_code == 200, q1.text
    d1 = q1.json()
    assert d1["cost"] > 0 and d1["shares"] > 0
    assert d1["potential_payout"] >= d1["cost"] - 0.01

    q2 = user_session.post(f"{API}/trade/quote",
                           json={"market_id": m["id"], "side": "NO", "mode": "shares", "amount": 10},
                           timeout=10)
    assert q2.status_code == 200
    d2 = q2.json()
    assert d2["shares"] == 10
    assert d2["cost"] > 0


def test_execute_trade_changes_balance_and_price(user_session):
    before_me = user_session.get(f"{API}/auth/me", timeout=10).json()
    before_bal = float(before_me["balance"])

    m_before = _first_open_market(user_session)
    yes_before = m_before["yes_price"]

    r = user_session.post(f"{API}/trade",
                          json={"market_id": m_before["id"], "side": "YES", "mode": "cash", "amount": 25},
                          timeout=15)
    assert r.status_code == 200, r.text
    tr = r.json()
    assert "trade" in tr and tr["trade"]["shares"] > 0
    assert tr["new_balance"] == round(before_bal - tr["trade"]["cost"], 2)

    # verify persistence: /auth/me balance updated
    after_me = user_session.get(f"{API}/auth/me", timeout=10).json()
    assert round(float(after_me["balance"]), 2) == tr["new_balance"]

    # verify market price moved up (YES buy)
    m_after = user_session.get(f"{API}/markets/{m_before['id']}", timeout=10).json()
    assert m_after["yes_price"] >= yes_before

    # verify position exists
    pos = user_session.get(f"{API}/positions", timeout=10).json()["positions"]
    assert any(p["market_id"] == m_before["id"] and p["side"] == "YES" for p in pos)


def test_close_position(user_session):
    positions = user_session.get(f"{API}/positions", timeout=10).json()["positions"]
    if not positions:
        pytest.skip("No positions to close")
    pid = positions[0]["id"]
    before_bal = float(user_session.get(f"{API}/auth/me").json()["balance"])
    r = user_session.post(f"{API}/positions/{pid}/close", timeout=15)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["proceeds"] >= 0
    after_bal = float(user_session.get(f"{API}/auth/me").json()["balance"])
    assert round(after_bal - before_bal, 2) == round(data["proceeds"], 2)


def test_trade_insufficient_balance(user_session):
    m = _first_open_market(user_session)
    r = user_session.post(f"{API}/trade",
                          json={"market_id": m["id"], "side": "YES", "mode": "cash", "amount": 999999},
                          timeout=10)
    assert r.status_code == 400


def test_trade_unauth():
    m = requests.get(f"{API}/markets").json()["markets"][0]
    r = requests.post(f"{API}/trade",
                      json={"market_id": m["id"], "side": "YES", "mode": "cash", "amount": 10},
                      timeout=10)
    assert r.status_code == 401


# ---------- wallet ----------
def test_wallet_endpoint(user_session):
    r = user_session.get(f"{API}/wallet", timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert "balance" in data and "wallets" in data
    for chain in ("polygon", "base", "solana"):
        assert chain in data["wallets"]
        assert "address" in data["wallets"][chain]
        # ensure no private key leakage
        assert "private_key" not in data["wallets"][chain]
        assert "encrypted" not in data["wallets"][chain]


# ---------- admin auth guards ----------
def test_admin_forbidden_for_user(user_session):
    for path in ("/admin/config", "/admin/stats"):
        r = user_session.get(f"{API}{path}", timeout=10)
        assert r.status_code == 403, f"{path} returned {r.status_code}"


def test_admin_config_get_and_post(admin_session):
    r = admin_session.get(f"{API}/admin/config", timeout=10)
    assert r.status_code == 200
    d = r.json()
    for k in ("odds_api_key_masked", "odds_api_key_set", "stripe_enabled", "ai_enabled"):
        assert k in d
    r2 = admin_session.post(f"{API}/admin/config", json={"ai_enabled": True}, timeout=10)
    assert r2.status_code == 200 and r2.json()["ok"] is True


def test_admin_stats(admin_session):
    r = admin_session.get(f"{API}/admin/stats", timeout=10)
    assert r.status_code == 200
    d = r.json()
    for k in ("users", "markets_open", "trades", "total_volume"):
        assert k in d


def test_admin_create_and_resolve_manual_market(admin_session, user_session):
    payload = {
        "category": "Soccer",
        "league": "TEST League",
        "icon": "⚽",
        "question": "TEST_ Will this market be resolved YES?",
        "home_team": "Alpha",
        "away_team": "Beta",
        "starts_at": "2030-01-01T00:00:00+00:00",
        "initial_yes_probability": 0.5,
    }
    r = admin_session.post(f"{API}/admin/markets", json=payload, timeout=15)
    assert r.status_code == 200, r.text
    mid = r.json()["market_id"]

    # user buys YES
    tr = user_session.post(f"{API}/trade",
                           json={"market_id": mid, "side": "YES", "mode": "cash", "amount": 20},
                           timeout=15)
    assert tr.status_code == 200
    shares_bought = tr.json()["trade"]["shares"]
    bal_before_resolve = float(user_session.get(f"{API}/auth/me").json()["balance"])

    # admin resolves YES
    rr = admin_session.post(f"{API}/admin/markets/{mid}/resolve",
                            json={"outcome": "YES"}, timeout=15)
    assert rr.status_code == 200, rr.text
    assert rr.json()["winners_paid"] >= 1

    # user balance credited by ~= shares_bought * 1.0
    bal_after = float(user_session.get(f"{API}/auth/me").json()["balance"])
    assert round(bal_after - bal_before_resolve, 2) == round(shares_bought, 2)


# ---------- AI ----------
def test_market_ai_insight(user_session):
    m = _first_open_market(user_session)
    r = user_session.get(f"{API}/markets/{m['id']}/ai", timeout=60)
    # Allow 503 if LLM provider is down, but expect 200 typically
    assert r.status_code in (200, 503), r.text
    if r.status_code == 200:
        data = r.json()
        # Should have some analytical fields; be lenient
        assert isinstance(data, dict) and len(data) > 0


def test_market_ai_unauth():
    m = requests.get(f"{API}/markets").json()["markets"][0]
    r = requests.get(f"{API}/markets/{m['id']}/ai", timeout=10)
    assert r.status_code == 401
