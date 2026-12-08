"""Operator sessions and scanner credentials for the single-workspace API."""

import hashlib
import hmac
import ipaddress
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import LOCAL_HOSTS, get_settings
from app.database import get_db
from app.models.dashboard_session import DashboardSession

ALGORITHM = "HS256"
SESSION_COOKIE = "pipelineguard_session"
password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)
_dummy_hash = password_hasher.hash(secrets.token_urlsafe())
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]
Database = Annotated[Session, Depends(get_db)]


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required or credentials are invalid",
        headers={"WWW-Authenticate": "Bearer"},
    )


def hash_password(password: str) -> str:
    """Generate an Argon2id operator password hash for initial setup."""
    if not 15 <= len(password) <= 1024:
        raise ValueError("Operator passwords must contain between 15 and 1024 characters")
    return password_hasher.hash(password)


def authenticate_dashboard_user(username: str, password: str) -> bool:
    settings = get_settings()
    username_ok = secrets.compare_digest(username.encode(), settings.dashboard_username.encode())
    try:
        password_ok = password_hasher.verify(password, settings.dashboard_password_hash or _dummy_hash)
    except (ValueError, TypeError, UnknownHashError):
        password_ok = False
    return username_ok and password_ok and len(settings.jwt_secret.encode()) >= 32


def create_access_token(username: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": username, "role": "dashboard", "iat": now,
         "exp": now + timedelta(minutes=settings.jwt_expiry_minutes)},
        settings.jwt_secret,
        algorithm=ALGORITHM,
    )


def _credential_version() -> str:
    settings = get_settings()
    material = f"{settings.dashboard_username}\0{settings.dashboard_password_hash}".encode()
    return hmac.digest(settings.jwt_secret.encode(), material, "sha256").hex()


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_session(request: Request, db: Session) -> DashboardSession | None:
    token = request.cookies.get(SESSION_COOKIE, "")
    if len(token) != 43 or not token.isascii():
        return None
    session = db.get(DashboardSession, _token_digest(token))
    if (
        session is None or session.expires_at <= int(time.time())
        or not secrets.compare_digest(session.credential_version, _credential_version())
    ):
        return None
    return session


def create_session(request: Request, db: Session) -> str:
    now = int(time.time())
    previous = request.cookies.get(SESSION_COOKIE, "")
    expired = DashboardSession.expires_at <= now
    if len(previous) == 43 and previous.isascii():
        expired = expired | (DashboardSession.token_digest == _token_digest(previous))
    db.execute(delete(DashboardSession).where(expired))
    token = secrets.token_urlsafe(32)
    db.add(DashboardSession(
        token_digest=_token_digest(token),
        credential_version=_credential_version(),
        expires_at=now + get_settings().jwt_expiry_minutes * 60,
    ))
    db.commit()
    return token


def require_browser_origin(request: Request) -> None:
    if (
        request.headers.get("origin") not in get_settings().origins
        or request.headers.get("x-pipelineguard-csrf") != "1"
    ):
        raise HTTPException(status_code=403, detail="Request origin could not be verified")


def is_local_development(request: Request) -> bool:
    if not get_settings().loopback_access or request.client is None:
        return False
    if request.url.hostname not in LOCAL_HOSTS and request.url.hostname != "::1":
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def require_dashboard_user(credentials: Bearer, request: Request, db: Database) -> dict:
    settings = get_settings()
    if credentials is not None:
        if len(settings.jwt_secret.encode()) < 32:
            raise unauthorized()
        try:
            payload = jwt.decode(
                credentials.credentials,
                settings.jwt_secret,
                algorithms=[ALGORITHM],
                options={"require": ["sub", "exp", "iat", "role"]},
            )
        except jwt.InvalidTokenError:
            raise unauthorized() from None
        if payload.get("role") != "dashboard" or payload.get("sub") != settings.dashboard_username:
            raise unauthorized()
        return {"username": payload["sub"], "role": "dashboard"}
    if "authorization" in request.headers:
        raise unauthorized()
    if get_session(request, db) is not None:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            require_browser_origin(request)
        return {"username": settings.dashboard_username, "role": "dashboard"}
    if is_local_development(request):
        if request.method not in {"GET", "HEAD", "OPTIONS"} and "origin" in request.headers:
            require_browser_origin(request)
        return {"username": "admin", "role": "dashboard"}
    raise unauthorized()


def require_scanner_token(credentials: Bearer, request: Request) -> dict:
    expected = get_settings().scanner_api_token.encode()
    if credentials and len(expected) >= 32 and secrets.compare_digest(credentials.credentials.encode(), expected):
        return {"role": "scanner"}
    if "authorization" not in request.headers and "origin" not in request.headers and is_local_development(request):
        return {"role": "scanner"}
    raise unauthorized()


DashboardUser = Annotated[dict, Depends(require_dashboard_user)]
ScannerClient = Annotated[dict, Depends(require_scanner_token)]
