"""Optional ASGI middleware and FastAPI dependency for flag-gated RBAC enforcement."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from security.access.config import AccessPolicyConfig
from security.access.models import AccessDecision, AccessPrincipal
from security.access.rbac import AccessEvaluator

PrincipalExtractor = Callable[[Headers], AccessPrincipal | None]


class AccessControlMiddleware:
    """Optional ASGI wrapper enforcing RBAC policy when config.enabled is True.

    When config.enabled is False (default), forwards every request untouched.
    """

    def __init__(
        self,
        app: ASGIApp,
        config: AccessPolicyConfig,
        evaluator: AccessEvaluator,
        *,
        principal_extractor: PrincipalExtractor | None = None,
        exempt_prefixes: tuple[str, ...] = (
            "/api/health",
            "/api/test",
            "/api/auth/",
            "/.well-known/",
            "/robots.txt",
        ),
    ) -> None:
        self.app = app
        self._config = config
        self._evaluator = evaluator
        self._principal_extractor = principal_extractor
        self._exempt_prefixes = exempt_prefixes

    def _extract_principal(self, headers: Headers) -> AccessPrincipal | None:
        if self._principal_extractor is not None:
            resolved = self._principal_extractor(headers)
            if resolved is not None:
                return resolved
        auth_header = headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
            return self._evaluator.resolve_bearer_token(token)
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self._config.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        method = str(scope.get("method", "GET")).upper()
        if (
            not (path == "/api" or path.startswith("/api/"))
            or method == "OPTIONS"
            or any(path.startswith(prefix) for prefix in self._exempt_prefixes)
        ):
            await self.app(scope, receive, send)
            return

        operation = self._evaluator.resolve_operation(method, path)
        if operation is None and not self._config.fail_closed_unmapped:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        principal = self._extract_principal(headers)
        mfa_code = headers.get("x-pipelineguard-mfa")
        decision = self._evaluator.authorize(
            principal,
            operation or f"{method.lower()}:{path}",
            mfa_code=mfa_code,
        )
        if not decision.allowed:
            await JSONResponse({"detail": decision.reason}, status_code=decision.http_status)(
                scope, receive, send
            )
            return

        scope["pipelineguard_access_decision"] = decision
        await self.app(scope, receive, send)


def require_access(
    operation: str,
    evaluator: AccessEvaluator,
    *,
    principal_resolver: Callable[[Request], AccessPrincipal | None] | None = None,
) -> Callable[[Request], AccessDecision]:
    """Build a FastAPI dependency enforcing an operation permission behind config.enabled."""

    def _dependency(request: Request) -> AccessDecision:
        existing = request.scope.get("pipelineguard_access_decision")
        if isinstance(existing, AccessDecision) and existing.operation == operation and existing.allowed:
            return existing

        principal: AccessPrincipal | None = None
        if principal_resolver is not None:
            principal = principal_resolver(request)
        if principal is None:
            auth_header = request.headers.get("authorization", "")
            if auth_header.lower().startswith("bearer "):
                principal = evaluator.resolve_bearer_token(auth_header[7:].strip())

        mfa_code = request.headers.get("x-pipelineguard-mfa")
        decision = evaluator.authorize(principal, operation, mfa_code=mfa_code)
        if not decision.allowed:
            code = (
                status.HTTP_401_UNAUTHORIZED
                if decision.http_status == 401
                else status.HTTP_403_FORBIDDEN
            )
            raise HTTPException(status_code=code, detail=decision.reason)
        return decision

    return _dependency


def depends_access(
    operation: str,
    evaluator: AccessEvaluator,
    *,
    principal_resolver: Callable[[Request], AccessPrincipal | None] | None = None,
) -> object:
    """Convenience FastAPI Depends() wrapper for route signatures."""
    return Depends(require_access(operation, evaluator, principal_resolver=principal_resolver))
