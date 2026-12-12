"""Operator sign-in and browser session lifecycle."""

import logging

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.auth import (
    SESSION_COOKIE,
    Database,
    authenticate_dashboard_user,
    create_access_token,
    create_session,
    get_session,
    is_local_development,
    require_browser_origin,
)
from app.config import get_settings

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
logger = logging.getLogger("pipelineguard.audit")
COOKIE_AUTH_SCHEME = "cookie"
BEARER_AUTH_SCHEME = "bearer"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)
    browser_session: bool = False


class LoginResponse(BaseModel):
    access_token: str | None = None
    token_type: str
    expires_in: int


@router.post("/login", response_model=LoginResponse, response_model_exclude_none=True)
def login(credentials: LoginRequest, request: Request, response: Response, db: Database):
    if credentials.browser_session or "origin" in request.headers:
        require_browser_origin(request)
    if not authenticate_dashboard_user(credentials.username, credentials.password):
        logger.warning("operator_login_rejected")
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    expires_in = settings.jwt_expiry_minutes * 60
    if credentials.browser_session:
        token = create_session(request, db)
        response.set_cookie(
            SESSION_COOKIE, token, max_age=expires_in, path="/api",
            httponly=True, secure=settings.cookie_secure, samesite="strict",
        )
        result = LoginResponse(token_type=COOKIE_AUTH_SCHEME, expires_in=expires_in)
    else:
        result = LoginResponse(
            access_token=create_access_token(credentials.username), token_type=BEARER_AUTH_SCHEME,
            expires_in=expires_in,
        )
    logger.info("operator_login_succeeded")
    return result


@router.get("/session")
def session_status(request: Request, db: Database):
    return {
        "authenticated": get_session(request, db) is not None,
        "development_access": is_local_development(request),
    }


@router.post("/logout")
def logout(request: Request, response: Response, db: Database):
    require_browser_origin(request)
    session = get_session(request, db)
    if session is not None:
        db.delete(session)
        db.commit()
        logger.info("operator_logout_succeeded")
    response.delete_cookie(
        SESSION_COOKIE, path="/api", httponly=True,
        secure=get_settings().cookie_secure, samesite="strict",
    )
    return {"authenticated": False}
