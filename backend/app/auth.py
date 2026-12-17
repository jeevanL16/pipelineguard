"""Operator API-token and scanner authentication for the single-workspace API."""

import ipaddress
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import LOCAL_HOSTS, get_settings
from app.database import get_db

ALGORITHM = "HS256"
bearer_scheme = HTTPBearer(auto_error=False)
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]
Database = Annotated[Session, Depends(get_db)]


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required or credentials are invalid",
        headers={"WWW-Authenticate": "Bearer"},
    )


def operator_token_is_valid(token: str) -> bool:
    expected = get_settings().operator_api_token.encode()
    return len(expected) >= 32 and secrets.compare_digest(token.encode(), expected)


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


def get_client_ip(request: Request) -> str:
    """Return a validated client IP address for IP-based rate limiting."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        candidate = forwarded.split(",", 1)[0].strip()
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            pass
    if request.client and request.client.host:
        try:
            return str(ipaddress.ip_address(request.client.host))
        except ValueError:
            return request.client.host
    return "unknown"


def require_public_request(credentials: Bearer, request: Request) -> dict:
    """Allow unauthenticated public scanning while enforcing CSRF/origin on browser mutations."""
    if request.method not in {"GET", "HEAD", "OPTIONS"} and "origin" in request.headers:
        require_browser_origin(request)
    if credentials is not None:
        if not operator_token_is_valid(credentials.credentials):
            raise unauthorized()
        return {"username": "operator", "role": "dashboard", "is_operator": True}
    if "authorization" in request.headers:
        raise unauthorized()
    if is_local_development(request):
        return {"username": "admin", "role": "dashboard", "is_operator": True}
    return {"username": "public", "role": "public", "is_operator": False}


def require_dashboard_user(credentials: Bearer, request: Request) -> dict:
    if credentials is not None:
        if not operator_token_is_valid(credentials.credentials):
            raise unauthorized()
        if request.method not in {"GET", "HEAD", "OPTIONS"} and "origin" in request.headers:
            require_browser_origin(request)
        return {"username": "operator", "role": "dashboard"}
    if "authorization" in request.headers:
        raise unauthorized()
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
PublicRequest = Annotated[dict, Depends(require_public_request)]
ScannerClient = Annotated[dict, Depends(require_scanner_token)]
