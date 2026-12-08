"""Request limits and response headers for the API and built dashboard."""

import logging
import time
from threading import Lock
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings

MAX_API_BODY = 64 * 1024
WINDOW_SECONDS = 60
logger = logging.getLogger("pipelineguard.audit")
BASE_CSP = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
DASHBOARD_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self'; worker-src 'self'; "
    "connect-src 'self' https://api.github.com; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'"
)


class RateLimit:
    def __init__(self):
        self._lock = Lock()
        self._window = -1
        self._counts: dict[tuple[str, str], int] = {}

    def allow(self, path: str, address: str) -> bool:
        window = int(time.monotonic() // WINDOW_SECONDS)
        keys = [(("api", address), 600)]
        if path == "/api/auth/login":
            keys += [(("login", address), 8), (("login", "*"), 30)]
        with self._lock:
            if self._window != window:
                self._counts.clear()
                self._window = window
            if len(self._counts) >= 10_000 and any(key not in self._counts for key, _ in keys):
                return False
            if any(self._counts.get(key, 0) >= limit for key, limit in keys):
                return False
            for key, _ in keys:
                self._counts[key] = self._counts.get(key, 0) + 1
            return True


class SecurityMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.settings = settings
        self.limit = RateLimit()

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        method = scope["method"]
        api = path == "/api" or path.startswith("/api/")
        private = api or path == "/app" or path.startswith("/app/")
        request_id = uuid4().hex
        started = False

        async def secure_send(message: Message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name in ("server", "x-powered-by"):
                    if name in headers:
                        del headers[name]
                content_type = headers.get("content-type", "")
                if self.settings.production or not content_type.startswith("text/html"):
                    headers["Content-Security-Policy"] = (
                        DASHBOARD_CSP if content_type.startswith("text/html") else BASE_CSP
                    )
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
                headers["X-Request-ID"] = request_id
                if self.settings.production:
                    headers["Strict-Transport-Security"] = "max-age=31536000"
                if private:
                    headers["Cache-Control"] = "no-store"
                    headers["X-Robots-Tag"] = "noindex, nofollow"
            await send(message)

        async def reject(code: int, detail: str, headers: dict[str, str] | None = None):
            await JSONResponse({"detail": detail}, status_code=code, headers=headers)(
                scope, receive, secure_send
            )

        normalized = path.replace("\\", "/").lower()
        if normalized != "/.well-known/security.txt" and (
            any(part.startswith(".") for part in normalized.split("/"))
            or normalized.endswith((".sql", ".bak", ".db", ".sqlite", ".sqlite3", ".log"))
        ):
            await reject(404, "Not found")
            return

        if api and method != "OPTIONS":
            address = scope.get("client")
            if not self.limit.allow(path.rstrip("/"), address[0] if address else ""):
                if path.rstrip("/") == "/api/auth/login":
                    logger.warning("operator_login_rate_limited")
                await reject(429, "Too many requests", {"Retry-After": str(WINDOW_SECONDS)})
                return

        if api and method not in {"GET", "HEAD", "OPTIONS"}:
            headers = Headers(scope=scope)
            try:
                length = int(headers.get("content-length", "0"))
            except ValueError:
                length = -1
            if length < 0 or len(headers.getlist("content-length")) > 1:
                await reject(400, "Invalid request body")
                return
            if length > MAX_API_BODY:
                await reject(413, "Request body too large")
                return
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > MAX_API_BODY:
                    await reject(413, "Request body too large")
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            if body and headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
                await reject(415, "Expected an application/json request")
                return

            sent_body = False

            async def replay():
                nonlocal sent_body
                if not sent_body:
                    sent_body = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            request_receive = replay
        else:
            request_receive = receive

        try:
            await self.app(scope, request_receive, secure_send)
        except Exception:
            logger.error("request_failed request_id=%s", request_id)
            if started:
                raise
            await reject(500, "Internal server error")
