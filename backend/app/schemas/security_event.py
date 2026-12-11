from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.config import get_settings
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
    file_path: str | None = Field(default=None, max_length=500, pattern=r"^[^\x00]+$")
    line_number: int | None = Field(default=None, strict=True, ge=1, le=10_000_000)
    code_snippet: str | None = Field(default=None, max_length=4000, pattern=r"^[^\x00]+$")
    log_text: str | None = Field(default=None, max_length=65536, pattern=r"^[^\x00]*$")
    timestamp: datetime | None = None

    @model_validator(mode="after")
    def reject_log_text_when_scan_disabled(self):
        if self.log_text is not None and not get_settings().ingest_scan_enabled:
            raise ValueError("Extra inputs are not permitted")
        return self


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
    file_path: str | None = None
    line_number: int | None = None
    code_snippet: str | None = None
    fingerprint: str | None = None
    commit_sha: str | None = None
    is_demo: bool | None = False
    timestamp: datetime | None
    created_at: datetime
