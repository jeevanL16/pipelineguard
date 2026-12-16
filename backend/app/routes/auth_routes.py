"""Public status for the optional operator API token."""

from fastapi import APIRouter, Request
from app.auth import Bearer, is_local_development, operator_token_is_valid

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.get("/session")
def session_status(request: Request, credentials: Bearer):
    authenticated = bool(credentials and operator_token_is_valid(credentials.credentials))
    if "authorization" in request.headers and not authenticated:
        return {"authenticated": False, "development_access": False}
    return {
        "authenticated": authenticated,
        "development_access": is_local_development(request),
    }
