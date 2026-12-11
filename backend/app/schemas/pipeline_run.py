from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.validation import Branch, Identifier, StateLabel


class PipelineRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: Identifier
    pipeline_id: int = Field(strict=True, ge=1, le=2_147_483_647)
    branch: Branch | None = None
    status: StateLabel = "QUEUED"
    risk_score: int | None = Field(default=None, strict=True, ge=0, le=100)
    started_at: datetime | None = None
    completed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_time_order(self):
        if self.started_at and self.completed_at:
            started = self.started_at if self.started_at.tzinfo else self.started_at.replace(tzinfo=timezone.utc)
            completed = self.completed_at if self.completed_at.tzinfo else self.completed_at.replace(tzinfo=timezone.utc)
            if completed < started:
                raise ValueError("Completion must be at or after the start time")
        return self


class PipelineRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: str
    pipeline_id: int
    branch: str | None
    status: str
    risk_score: int | None = None
    is_demo: bool | None = False
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
