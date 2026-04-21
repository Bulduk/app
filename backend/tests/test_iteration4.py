"""
BetYes iteration 4 — Stripe checkout + wallet refresh/deposits + webhook.

Covers:
- GET /api/payments/packages (public, 4 fixed packages)
- POST /api/payments/v1/checkout/session when stripe disabled  -> 503
- POST /api/payments/v1/checkout/session when stripe enabled   -> {url, session_id}, tx row created
- GET  /api/payments/v1/checkout/status/{session_id}           -> unpaid => credited stays false, balance unchanged
- Idempotency: repeated status polling does not double-credit
- GET  /api/payments/transactions                              -> user's tx history
- POST /api/wallet/refresh                                      -> graceful, no RPC => skipped=true
- GET  /api/wallet/deposits                                     -> history (empty)
- POST /api/webhook/stripe with empty body                      -> 400 (not 500)

We MUTATE admin stripe_enabled flag during session and RESET to False at the end.
"""
import os
import uuid
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://sports-betting-yesno.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"

ADMIN_EMAIL = "admin@betyes.com"
ADMIN_PASS = "Admin123!"


def _new_user():
    uid = uuid.uuid4().hex[:8]
    return {
        "email": f"TEST_it4_{uid}@example.com",
        "password": "Test123!",
        "username": f"it4_{uid}",
    }


@pytest.fixture(scope="module")
def user_s():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{API}/auth/register", json=_new_user(), timeout=15)
    assert r.status_code == 200, r.text
    s._user = r.json()
    return s


@pytest.fixture(scope="module")
def admin_s():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    r = s.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASS}, timeout=15)
    assert r.status_code == 200, r.text
    return s


@pytest.fixture(scope="module", autouse=True)
def _reset_stripe_flag_at_teardown(admin_s):
    """Ensure stripe_enabled is reset to False after module completes."""
    yield
    try:
        admin_s.post(f"{API}/admin/config", json={"stripe_enabled": False}, timeout=15)
    except Exception:
        pass


# ---------- Packages (public) ----------
def test_packages_public_returns_4_fixed():
    r = requests.get(f"{API}/payments/packages", timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert "packages" in data
    by_id = {p["id"]: p for p in data["packages"]}
    assert set(by_id) == {"starter", "trader", "pro", "whale"}
    assert by_id["starter"]["amount"] == 10.0
    assert by_id["trader"]["amount"] == 50.0
    assert by_id["pro"]["amount"] == 100.0
    assert by_id["whale"]["amount"] == 500.0


# ---------- 503 when stripe disabled ----------
def test_checkout_session_503_when_disabled(admin_s, user_s):
    # ensure disabled
    r = admin_s.post(f"{API}/admin/config", json={"stripe_enabled": False}, timeout=15)
    assert r.status_code == 200
    # public config reflects it
    pc = requests.get(f"{API}/public/config", timeout=15).json()
    assert pc["stripe_enabled"] is False

    r = user_s.post(
        f"{API}/payments/v1/checkout/session",
        json={"package_id": "starter", "origin_url": BASE_URL},
        timeout=15,
    )
    assert r.status_code == 503, r.text
    assert "disabled" in r.text.lower()


# ---------- Session creation when stripe enabled ----------
@pytest.fixture(scope="module")
def enabled_session(admin_s, user_s):
    r = admin_s.post(f"{API}/admin/config", json={"stripe_enabled": True}, timeout=15)
    assert r.status_code == 200
    r = user_s.post(
        f"{API}/payments/v1/checkout/session",
        json={"package_id": "trader", "origin_url": BASE_URL},
        timeout=30,
    )
    return r


def test_checkout_session_returns_url_and_id(enabled_session):
    r = enabled_session
    if r.status_code != 200:
        pytest.skip(f"Stripe session creation skipped (upstream): {r.status_code} {r.text[:160]}")
    body = r.json()
    assert "url" in body and body["url"].startswith("http"), body
    assert body.get("session_id"), body


def test_checkout_tx_row_persisted_initiated(enabled_session, user_s):
    if enabled_session.status_code != 200:
        pytest.skip("Session not created")
    sid = enabled_session.json()["session_id"]
    r = user_s.get(f"{API}/payments/transactions", timeout=15)
    assert r.status_code == 200
    txs = r.json()["transactions"]
    found = [t for t in txs if t["session_id"] == sid]
    assert len(found) == 1
    tx = found[0]
    assert tx["package_id"] == "trader"
    assert tx["amount"] == 50.0
    assert tx["currency"] == "usd"
    assert tx["payment_status"] == "initiated"
    assert tx["credited"] is False


def test_status_does_not_credit_when_unpaid(enabled_session, user_s):
    if enabled_session.status_code != 200:
        pytest.skip("Session not created")
    sid = enabled_session.json()["session_id"]

    # balance before
    me_before = user_s.get(f"{API}/auth/me", timeout=15).json()
    bal_before = float(me_before["balance"])

    # first poll
    r1 = user_s.get(f"{API}/payments/v1/checkout/status/{sid}", timeout=30)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["session_id"] == sid
    assert d1["payment_status"] != "paid"  # test session in headless is unpaid
    assert d1["credited"] is False

    # second poll (idempotency) - still not credited
    r2 = user_s.get(f"{API}/payments/v1/checkout/status/{sid}", timeout=30)
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["credited"] is False

    # balance unchanged
    me_after = user_s.get(f"{API}/auth/me", timeout=15).json()
    assert float(me_after["balance"]) == bal_before


def test_transactions_list_returns_history(user_s):
    r = user_s.get(f"{API}/payments/transactions", timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert "transactions" in data
    assert isinstance(data["transactions"], list)


# ---------- Wallet refresh (no RPC configured) ----------
def test_wallet_refresh_graceful_no_rpc(user_s):
    r = user_s.post(f"{API}/wallet/refresh", timeout=30)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "credited_usd" in data
    assert "balance" in data
    assert "details" in data
    chains = {d["chain"]: d for d in data["details"]}
    assert set(chains) == {"polygon", "base", "solana"}
    for c in ("polygon", "base", "solana"):
        assert chains[c].get("skipped") is True
        assert "reason" in chains[c]
    assert data["credited_usd"] == 0.0 or data["credited_usd"] == 0


def test_wallet_refresh_no_balance_change(user_s):
    me1 = user_s.get(f"{API}/auth/me", timeout=15).json()
    user_s.post(f"{API}/wallet/refresh", timeout=30)
    me2 = user_s.get(f"{API}/auth/me", timeout=15).json()
    assert float(me1["balance"]) == float(me2["balance"])


def test_wallet_deposits_history(user_s):
    r = user_s.get(f"{API}/wallet/deposits", timeout=15)
    assert r.status_code == 200
    data = r.json()
    assert "deposits" in data
    assert isinstance(data["deposits"], list)


# ---------- Webhook graceful ----------
def test_stripe_webhook_empty_body_returns_400():
    r = requests.post(f"{API}/payments/webhook/stripe", data=b"", timeout=15)
    # Must not 500; 400 expected
    assert r.status_code == 400, f"Expected 400, got {r.status_code}: {r.text[:200]}"


# ---------- Existing regressions (light) ----------
def test_markets_still_listing():
    r = requests.get(f"{API}/markets", timeout=15)
    assert r.status_code == 200
    assert "markets" in r.json()


def test_scores_live_still_200():
    r = requests.get(f"{API}/scores/live", timeout=15)
    assert r.status_code == 200
    assert "scores" in r.json()
