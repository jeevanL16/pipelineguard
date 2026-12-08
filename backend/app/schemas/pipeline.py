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
    created_at: datetime | None
