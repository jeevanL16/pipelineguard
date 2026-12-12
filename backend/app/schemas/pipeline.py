from datetime import datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.validation import Branch, Identifier, Label, StateLabel


class PipelineCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pipeline_id: Identifier
    name: Label
    repository: str | None = Field(default=None, max_length=500)
    branch: Branch | None = None
    status: StateLabel = "ACTIVE"

    @field_validator("repository")
    @classmethod
    def repository_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if any(char.isspace() or ord(char) < 32 for char in value) or "\\" in value:
            raise ValueError("Expected an HTTP(S) repository URL")
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"} or not url.hostname or url.username is not None
            or url.query or url.fragment
        ):
            raise ValueError("Expected an HTTP(S) repository URL without credentials, query, or fragment")
        return value


class PipelineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    pipeline_id: str
    name: str
    repository: str | None
    branch: str | None
    status: str
    is_demo: bool | None = False
    last_scan_at: datetime | None = None
    last_scan_status: str | None = "never"
    last_scan_ref: str | None = None
    last_scan_error: str | None = None
    last_scan_files: int | None = None
    created_at: datetime | None

    @field_validator("last_scan_status", mode="before")
    @classmethod
    def default_scan_status(cls, value: str | None) -> str:
        return value or "never"


class ScanAllResponse(BaseModel):
    queued_count: int
    skipped_count: int
    queued_pipeline_ids: list[str]
    github_token_configured: bool
    message: str


class ScanConfigStatusResponse(BaseModel):
    github_token_configured: bool
    token_env_var: str
    unauthenticated_limit_per_hour: int
    unscanned_count: int
