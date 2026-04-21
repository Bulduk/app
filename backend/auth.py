"""JWT + bcrypt auth module: register, login, me, logout, admin seeding, brute force protection."""
import os
import uuid
import bcrypt
import jwt
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, HTTPException, Request, Response, Depends
from pydantic import BaseModel, EmailStr, Field
from typing import Optional

from wallets import generate_user_wallets, public_wallet_view

JWT_ALGORITHM = "HS256"
ACCESS_TTL_MIN = 60 * 24  # 24h for smoother DX
REFRESH_TTL_DAYS = 30
LOCKOUT_THRESHOLD = 5
LOCKOUT_MINUTES = 15


def _client_identifier(request, email: str) -> str:
    # Prefer X-Forwarded-For (first IP) when behind proxy/ingress.
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        ip = xff.split(",")[0].strip()
    elif request.client:
        ip = request.client.host
    else:
        ip = "unknown"
    # Primary bucket is email (account-level lockout); IP included for granularity.
    return f"{email}|{ip}"
STARTING_BALANCE = 1000.0  # demo/welcome balance in USD

router = APIRouter(prefix="/api/auth", tags=["auth"])


# ---------- models ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    username: Optional[str] = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    username: str
    role: str
    balance: float
    wallets: dict
    created_at: str


# ---------- helpers ----------
def hash_password(p: str) -> str:
    return bcrypt.hashpw(p.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode("utf-8"), h.encode("utf-8"))
    except Exception:
        return False


def _secret() -> str:
    return os.environ["JWT_SECRET"]


def create_access_token(user_id: str, email: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "type": "access",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TTL_MIN),
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "type": "refresh",
        "exp": datetime.now(timezone.utc) + timedelta(days=REFRESH_TTL_DAYS),
    }
    return jwt.encode(payload, _secret(), algorithm=JWT_ALGORITHM)


def _set_cookies(response: Response, access: str, refresh: str, request: Request = None):
    # Dynamic secure flag: True when traffic is already over HTTPS (via proxy header or scheme).
    secure = False
    try:
        if request is not None:
            proto = request.headers.get("x-forwarded-proto", "").lower()
            secure = proto == "https" or request.url.scheme == "https"
    except Exception:
        secure = False
    samesite = "none" if secure else "lax"
    response.set_cookie("access_token", access, httponly=True, secure=secure,
                        samesite=samesite, max_age=ACCESS_TTL_MIN * 60, path="/")
    response.set_cookie("refresh_token", refresh, httponly=True, secure=secure,
                        samesite=samesite, max_age=REFRESH_TTL_DAYS * 86400, path="/")


def _user_public(u: dict) -> dict:
    return {
        "id": u["id"],
        "email": u["email"],
        "username": u.get("username", ""),
        "role": u.get("role", "user"),
        "balance": float(u.get("balance", 0.0)),
        "wallets": public_wallet_view(u.get("wallets", {})),
        "created_at": u.get("created_at", ""),
    }


async def get_current_user(request: Request) -> dict:
    from server import db  # lazy import to avoid circular
    token = request.cookies.get("access_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


# ---------- brute force ----------
async def _check_lockout(db, identifier: str):
    now = datetime.now(timezone.utc)
    record = await db.login_attempts.find_one({"identifier": identifier}, {"_id": 0})
    if not record:
        return
    if record.get("count", 0) < LOCKOUT_THRESHOLD:
        return
    locked_until = record.get("locked_until")
    if not locked_until:
        return
    try:
        lu = datetime.fromisoformat(locked_until)
        if lu.tzinfo is None:
            lu = lu.replace(tzinfo=timezone.utc)
    except Exception:
        return
    if lu > now:
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in a few minutes.")


async def _record_failure(db, identifier: str):
    now = datetime.now(timezone.utc)
    await db.login_attempts.update_one(
        {"identifier": identifier},
        {"$inc": {"count": 1}, "$set": {"last_at": now.isoformat()}},
        upsert=True,
    )
    rec = await db.login_attempts.find_one({"identifier": identifier}, {"_id": 0}) or {}
    count = rec.get("count", 0)
    if count >= LOCKOUT_THRESHOLD:
        await db.login_attempts.update_one(
            {"identifier": identifier},
            {"$set": {"locked_until": (now + timedelta(minutes=LOCKOUT_MINUTES)).isoformat()}},
        )


async def _clear_failures(db, identifier: str):
    await db.login_attempts.delete_one({"identifier": identifier})


# ---------- routes ----------
@router.post("/register", response_model=UserOut)
async def register(payload: RegisterIn, request: Request, response: Response):
    from server import db
    email = payload.email.lower().strip()
    existing = await db.users.find_one({"email": email})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user_id = str(uuid.uuid4())
    wallets = generate_user_wallets()
    now = datetime.now(timezone.utc).isoformat()
    user_doc = {
        "id": user_id,
        "email": email,
        "username": (payload.username or email.split("@")[0]).strip()[:24],
        "password_hash": hash_password(payload.password),
        "role": "user",
        "balance": STARTING_BALANCE,
        "wallets": wallets,
        "created_at": now,
    }
    await db.users.insert_one(user_doc)
    access = create_access_token(user_id, email, "user")
    refresh = create_refresh_token(user_id)
    _set_cookies(response, access, refresh, request)
    return _user_public(user_doc)


@router.post("/login", response_model=UserOut)
async def login(payload: LoginIn, request: Request, response: Response):
    from server import db
    email = payload.email.lower().strip()
    identifier = _client_identifier(request, email)
    await _check_lockout(db, identifier)

    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user or not verify_password(payload.password, user["password_hash"]):
        await _record_failure(db, identifier)
        raise HTTPException(status_code=401, detail="Invalid email or password")

    await _clear_failures(db, identifier)
    access = create_access_token(user["id"], user["email"], user.get("role", "user"))
    refresh = create_refresh_token(user["id"])
    _set_cookies(response, access, refresh, request)
    return _user_public(user)


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: dict = Depends(get_current_user)):
    return _user_public(user)


@router.post("/refresh")
async def refresh_token(request: Request, response: Response):
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status_code=401, detail="No refresh token")
    try:
        payload = jwt.decode(token, _secret(), algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Refresh token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

    from server import db
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    access = create_access_token(user["id"], user["email"], user.get("role", "user"))
    secure = (request.headers.get("x-forwarded-proto", "").lower() == "https"
              or request.url.scheme == "https")
    samesite = "none" if secure else "lax"
    response.set_cookie("access_token", access, httponly=True, secure=secure,
                        samesite=samesite, max_age=ACCESS_TTL_MIN * 60, path="/")
    return {"ok": True}


# ---------- admin seeding ----------
async def seed_admin(db):
    email = os.environ.get("ADMIN_EMAIL", "admin@betyes.com").lower()
    pw = os.environ.get("ADMIN_PASSWORD", "Admin123!")
    existing = await db.users.find_one({"email": email})
    if existing is None:
        wallets = generate_user_wallets()
        await db.users.insert_one({
            "id": str(uuid.uuid4()),
            "email": email,
            "username": "admin",
            "password_hash": hash_password(pw),
            "role": "admin",
            "balance": 100000.0,
            "wallets": wallets,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    elif not verify_password(pw, existing["password_hash"]):
        await db.users.update_one(
            {"email": email},
            {"$set": {"password_hash": hash_password(pw), "role": "admin"}},
        )
