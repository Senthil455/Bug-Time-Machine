"""Pydantic request/response schemas for the public API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# --- errors -----------------------------------------------------------------

class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


# --- incidents ---------------------------------------------------------------

class IncidentIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    description: str = Field(default="", max_length=20_000)
    severity: Literal["sev1", "sev2", "sev3", "sev4"] = "sev3"
    reporter: str = Field(default="", max_length=200)
    repository_location: str = Field(default="", max_length=2_000)
    known_working_revision: str | None = Field(default=None, max_length=100)
    known_failing_revision: str | None = Field(default=None, max_length=100)
    occurred_at: datetime | None = None
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("repository_location")
    @classmethod
    def _strip_repo(cls, v: str) -> str:
        return v.strip()


class IncidentOut(BaseModel):
    id: str
    title: str
    description: str
    severity: str
    reporter: str
    repository_location: str
    known_working_revision: str | None
    known_failing_revision: str | None
    occurred_at: datetime | None
    created_at: datetime
    options: dict[str, Any]
    log_artifact_path: str | None = None
    latest_investigation_id: str | None = None

    model_config = {"from_attributes": True}


# --- investigations ----------------------------------------------------------

class InvestigationIn(BaseModel):
    incident_id: str
    config: dict[str, Any] = Field(default_factory=dict)


class InvestigationOut(BaseModel):
    id: str
    incident_id: str
    status: str
    current_stage: str
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: float | None
    error: str | None
    created_at: datetime
    config: dict[str, Any] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class TimelineEventOut(BaseModel):
    seq: int
    stage: str
    kind: str
    message: str
    data: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}


class HypothesisOut(BaseModel):
    id: str
    hypothesis_id: str
    description: str
    suspected_commit: str | None
    suspected_file: str | None
    suspected_function: str | None
    supporting_evidence: list[Any]
    contradicting_evidence: list[Any]
    confidence: float
    confidence_basis: str
    confidence_explanation: str
    recommended_experiment: str
    experiment_result: str | None
    status: str
    rank: int
    created_at: datetime

    model_config = {"from_attributes": True}


class EvidenceOut(BaseModel):
    id: str
    kind: str
    source: str
    summary: str
    origin: dict[str, Any]
    excerpt: str
    occurred_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CommitOut(BaseModel):
    sha: str
    short_sha: str
    author: str
    authored_at: datetime | None
    subject: str
    files_changed: list[str]
    insertions: int
    deletions: int
    is_last_known_working: bool
    is_first_known_failing: bool

    model_config = {"from_attributes": True}


# --- experiments --------------------------------------------------------------

class ExperimentIn(BaseModel):
    hypothesis_id: str | None = None
    revision_a: str = Field(min_length=4, max_length=64)
    revision_b: str | None = Field(default=None, max_length=64)
    test_command: str = Field(min_length=1, max_length=500)
    confirm: bool = False
    authorized_by: str | None = Field(default=None, max_length=200)


class ExperimentOut(BaseModel):
    id: str
    investigation_id: str
    hypothesis_id: str | None
    revision_a: str
    revision_b: str | None
    test_command: str
    status: str
    reproduction: str
    authorized_by: str | None
    authorized_at: datetime | None
    output_excerpt: str
    stderr_excerpt: str
    exit_code: int | None
    duration_seconds: float | None
    environment: dict[str, Any]
    error: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- repositories ---------------------------------------------------------------

class RepositoryInspectIn(BaseModel):
    location: str = Field(min_length=1, max_length=2_000)


# --- metrics / benchmarks -------------------------------------------------------

class MetricsOut(BaseModel):
    total_investigations: int
    active_investigations: int
    validated_hypotheses: int
    inconclusive_investigations: int
    avg_duration_seconds: float | None
    recent_incidents: list[IncidentOut]
    recent_activity: list[dict[str, Any]]
    success_rate: float | None


class BenchmarkRunOut(BaseModel):
    id: str
    dataset: str
    mode: str
    iteration: int
    is_demo_data: bool
    latency_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    tool_invocations: int
    failed_tool_invocations: int
    repeated_tool_invocations: int
    model_calls: int
    correct_root_cause: bool | None
    reproduction_success: bool | None
    created_at: datetime

    model_config = {"from_attributes": True}


class Paginated(BaseModel):
    items: list[Any]
    total: int
    page: int
    page_size: int
