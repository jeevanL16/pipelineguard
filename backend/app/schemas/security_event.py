from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.validation import Identifier

FindingStatus = Literal["OPEN", "INVESTIGATING", "RESOLVED", "FALSE_POSITIVE"]
Severity = Literal["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"]


class SecurityEventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: Identifier
    pipeline_id: Identifier | None = None
    source: Identifier
    event_type: Identifier
    severity: Severity
    risk_score: int = Field(default=0, strict=True, ge=0, le=100)
    status: FindingStatus = "OPEN"
    description: str = Field(min_length=1, max_length=4000, pattern=r"^[^\x00]+$")
    timestamp: datetime | None = None


class SecurityEventStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: FindingStatus


class SecurityEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: str
    pipeline_id: str | None
    source: str
    event_type: str
    severity: str
    risk_score: int
    status: str
    description: str
    timestamp: datetime | None
    created_at: datetime
