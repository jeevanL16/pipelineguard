"""Optional Prometheus /metrics and structured JSON logging with Phase E secret redaction.

Both capabilities remain OFF by default until explicitly enabled via environment configuration.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_REPO_ROOT = str(Path(__file__).resolve().parents[2])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from app.config import Settings  # noqa: E402
from security.secrets.protection.redact import SecretRedactingFilter  # noqa: E402

_ALLOWED_ROUTE_GROUPS: tuple[tuple[str, str], ...] = (
    ("/api/pipelines", "/api/pipelines"),
    ("/api/runs", "/api/runs"),
    ("/api/events", "/api/events"),
    ("/api/audit-logs", "/api/audit-logs"),
    ("/api/auth", "/api/auth"),
    ("/api/integrations", "/api/integrations"),
    ("/api/health", "/api/health"),
    ("/api/test", "/api/test"),
    ("/metrics", "/metrics"),
)


def classify_route_group(path: str) -> str:
    """Map raw paths to fixed low-cardinality groups (no user-controlled labels)."""
    for prefix, group in _ALLOWED_ROUTE_GROUPS:
        if path == prefix or path.startswith(prefix + "/"):
            return group
    return "/other"


def classify_status(status_code: int) -> str:
    """Bucket HTTP status codes into fixed classes (2xx, 3xx, 4xx, 5xx)."""
    if 200 <= status_code < 300:
        return "2xx"
    if 300 <= status_code < 400:
        return "3xx"
    if 400 <= status_code < 500:
        return "4xx"
    return "5xx"


class _JsonLogFormatter(logging.Formatter):
    """Formats already-redacted log records as compact single-line JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        return json.dumps(payload, ensure_ascii=True)


def configure_structured_logging(enabled: bool) -> None:
    """Attach Phase E SecretRedactingFilter and JSON formatter ONLY when flag enabled."""
    if not enabled:
        return
    redactor = SecretRedactingFilter()
    formatter = _JsonLogFormatter()
    for name in ("pipelineguard.audit", "pipelineguard.notifications", "pipelineguard"):
        log_obj = logging.getLogger(name)
        log_obj.setLevel(logging.INFO)
        if not any(isinstance(f, SecretRedactingFilter) for f in log_obj.filters):
            log_obj.addFilter(redactor)
        if not log_obj.handlers:
            log_obj.addHandler(logging.StreamHandler())
        for handler in log_obj.handlers:
            handler.setFormatter(formatter)
            if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
                handler.addFilter(redactor)


class _MetricsMiddleware:
    """Pure ASGI middleware recording fixed-cardinality HTTP request counts & latency."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        requests_total: Counter,
        request_duration: Histogram,
    ) -> None:
        self.app = app
        self._requests_total = requests_total
        self._request_duration = request_duration

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "GET")).upper()
        if method not in {"GET", "POST", "PATCH", "PUT", "DELETE", "HEAD", "OPTIONS"}:
            method = "OTHER"
        route_group = classify_route_group(str(scope.get("path", "/")))
        started = time.perf_counter()
        status_code = 500

        async def _capture(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
            await send(message)

        try:
            await self.app(scope, receive, _capture)
        finally:
            elapsed = max(0.0, time.perf_counter() - started)
            status_class = classify_status(status_code)
            self._requests_total.labels(
                method=method,
                route_group=route_group,
                status_class=status_class,
            ).inc()
            self._request_duration.labels(
                method=method,
                route_group=route_group,
            ).observe(elapsed)


def register_observability(app: FastAPI, settings: Settings) -> None:
    """Mount Prometheus /metrics endpoint & middleware strictly when enabled."""
    if not settings.metrics_enabled:
        return

    registry = CollectorRegistry()
    requests_total = Counter(
        "pipelineguard_http_requests_total",
        "Total HTTP requests grouped by method, route group, and status class",
        ("method", "route_group", "status_class"),
        registry=registry,
    )
    request_duration = Histogram(
        "pipelineguard_http_request_duration_seconds",
        "HTTP request latency seconds by method and route group",
        ("method", "route_group"),
        registry=registry,
    )

    @app.get("/metrics", include_in_schema=False)
    def metrics_endpoint(request: Request) -> Response:
        expected = settings.metrics_token.strip().encode()
        if len(expected) < 16:
            raise HTTPException(
                status_code=403,
                detail="Metrics bearer token must be configured (>= 16 chars)",
            )
        auth_hdr = request.headers.get("authorization", "")
        if not auth_hdr.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Metrics authentication required")
        presented = auth_hdr[7:].strip().encode()
        if not secrets.compare_digest(presented, expected):
            raise HTTPException(status_code=401, detail="Invalid metrics credentials")
        return Response(content=generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    app.add_middleware(
        _MetricsMiddleware,
        requests_total=requests_total,
        request_duration=request_duration,
    )
