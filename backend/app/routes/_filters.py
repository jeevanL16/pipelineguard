"""Shared query filters for server-side pipeline scoping and demo-row isolation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Query

from app.config import Settings


def apply_demo_filter(query: Query[Any], model_cls: Any, settings: Settings) -> Query[Any]:
    """Exclude demo-flagged rows unless PIPELINEGUARD_DEMO_MODE=true."""
    if settings.demo_mode:
        return query
    return query.filter(or_(model_cls.is_demo.is_(False), model_cls.is_demo.is_(None)))
