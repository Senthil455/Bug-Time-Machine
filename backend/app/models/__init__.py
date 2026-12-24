"""SQLAlchemy ORM models.

All timestamps are stored in UTC. Large artifacts (raw logs, full diffs)
are stored on disk via the storage layer, not in database rows; only
metadata and bounded excerpts live here.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, utcnow

# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class InvestigationStatus(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class HypothesisStatus(StrEnum):
    PROPOSED = "Proposed"
    UNDER_INVESTIGATION = "Under Investigation"
    SUPPORTED = "Supported"
    REJECTED = "Rejected"
    INCONCLUSIVE = "Inconclusive"
    VALIDATED = "Validated"


class EvidenceKind(StrEnum):
    VERIFIED_FACT = "verified_fact"
    OBSERVED_EVENT = "observed_event"
    CORRELATION = "correlation"
    HYPOTHESIS = "hypothesis"
    VALIDATED = "validated"


class ExperimentStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMEOUT = "timeout"
    BLOCKED = "blocked"  # declined/unsafe to run


class ExperimentReproduction(StrEnum):
    REPRODUCES = "reproduces"          # failure observed at suspect revision
    DOES_NOT_REPRODUCE = "does_not_reproduce"
    PASSES_BOTH = "passes_both"        # no failure at either revision
    INCONCLUSIVE = "inconclusive"


# ---------------------------------------------------------------------------
# Identity / tenancy
# ---------------------------------------------------------------------------

class Organization(Base, TimestampMixin):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    organization_id: Mapped[str | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(50), nullable=False, default="analyst")


# ---------------------------------------------------------------------------
# Repository connections
# ---------------------------------------------------------------------------

class RepositoryConnection(Base, TimestampMixin):
    __tablename__ = "repository_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Local path or validated remote URL. Remote is only used when explicitly allowed.
    location: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="local")  # local|remote
    last_inspected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    commit_count: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------------------
# Incidents & investigations
# ---------------------------------------------------------------------------

class Incident(Base, TimestampMixin):
    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="sev3")
    reporter: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    repository_location: Mapped[str] = mapped_column(Text, nullable=False, default="")
    known_working_revision: Mapped[str | None] = mapped_column(String(100))
    known_failing_revision: Mapped[str | None] = mapped_column(String(100))

    # Paths to uploaded artifacts (never raw blobs in the DB).
    log_artifact_path: Mapped[str | None] = mapped_column(Text)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    investigations: Mapped[list[Investigation]] = relationship(
        back_populates="incident", cascade="all, delete-orphan"
    )


class Investigation(Base, TimestampMixin):
    __tablename__ = "investigations"
    __table_args__ = (Index("ix_investigations_status", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[InvestigationStatus] = mapped_column(
        Enum(InvestigationStatus, values_callable=lambda e: [m.value for m in e]),
        default=InvestigationStatus.DRAFT,
        nullable=False,
    )
    current_stage: Mapped[str] = mapped_column(String(80), default="draft", nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)

    incident: Mapped[Incident] = relationship(back_populates="investigations")
    events: Mapped[list[InvestigationEvent]] = relationship(
        back_populates="investigation",
        cascade="all, delete-orphan",
        order_by="InvestigationEvent.seq",
    )
    evidence: Mapped[list[Evidence]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    hypotheses: Mapped[list[Hypothesis]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    executions: Mapped[list[AgentExecution]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )


class InvestigationEvent(Base):
    """Append-only progress/activity stream (used for SSE live updates)."""

    __tablename__ = "investigation_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    stage: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, default="info")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    investigation: Mapped[Investigation] = relationship(back_populates="events")


# ---------------------------------------------------------------------------
# Evidence & commits
# ---------------------------------------------------------------------------

class Evidence(Base, TimestampMixin):
    __tablename__ = "evidence"
    __table_args__ = (Index("ix_evidence_kind", "kind"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[EvidenceKind] = mapped_column(
        Enum(EvidenceKind, values_callable=lambda e: [m.value for m in e]), nullable=False
    )
    source: Mapped[str] = mapped_column(String(120), nullable=False)  # git|log|experiment|report
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    # Pointer back to the original source (e.g. commit sha, log file+offset).
    origin: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # Bounded excerpt of the underlying data (never the whole file).
    excerpt: Mapped[str] = mapped_column(Text, default="")
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    investigation: Mapped[Investigation] = relationship(back_populates="evidence")


class CommitRecord(Base, TimestampMixin):
    __tablename__ = "commit_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sha: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    short_sha: Mapped[str] = mapped_column(String(12), nullable=False)
    author: Mapped[str] = mapped_column(String(300), default="")
    authored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subject: Mapped[str] = mapped_column(Text, default="")
    files_changed: Mapped[list[str]] = mapped_column(JSON, default=list)
    insertions: Mapped[int] = mapped_column(Integer, default=0)
    deletions: Mapped[int] = mapped_column(Integer, default=0)
    is_last_known_working: Mapped[bool] = mapped_column(Boolean, default=False)
    is_first_known_failing: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        Index("ix_commit_records_inv_sha", "investigation_id", "sha"),
    )


# ---------------------------------------------------------------------------
# Hypotheses
# ---------------------------------------------------------------------------

class Hypothesis(Base, TimestampMixin):
    __tablename__ = "hypotheses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[str] = mapped_column(String(40), nullable=False)  # e.g. H1
    description: Mapped[str] = mapped_column(Text, nullable=False)
    suspected_commit: Mapped[str | None] = mapped_column(String(64))
    suspected_file: Mapped[str | None] = mapped_column(Text)
    suspected_function: Mapped[str | None] = mapped_column(String(300))

    supporting_evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    contradicting_evidence: Mapped[list[Any]] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    confidence_basis: Mapped[str] = mapped_column(Text, default="heuristic")  # heuristic|validated
    confidence_explanation: Mapped[str] = mapped_column(Text, default="")
    recommended_experiment: Mapped[str] = mapped_column(Text, default="")
    experiment_result: Mapped[str | None] = mapped_column(Text)
    status: Mapped[HypothesisStatus] = mapped_column(
        Enum(HypothesisStatus, values_callable=lambda e: [m.value for m in e]),
        default=HypothesisStatus.PROPOSED,
        nullable=False,
    )
    rank: Mapped[int] = mapped_column(Integer, default=0)

    investigation: Mapped[Investigation] = relationship(back_populates="hypotheses")


# ---------------------------------------------------------------------------
# Reproduction experiments
# ---------------------------------------------------------------------------

class ReproductionExperiment(Base, TimestampMixin):
    __tablename__ = "reproduction_experiments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hypothesis_id: Mapped[str | None] = mapped_column(
        ForeignKey("hypotheses.id", ondelete="SET NULL"), nullable=True
    )
    revision_a: Mapped[str] = mapped_column(String(64), nullable=False)  # suspect revision
    revision_b: Mapped[str | None] = mapped_column(String(64))           # baseline revision
    test_command: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ExperimentStatus] = mapped_column(
        Enum(ExperimentStatus, values_callable=lambda e: [m.value for m in e]),
        default=ExperimentStatus.PENDING,
    )
    reproduction: Mapped[ExperimentReproduction] = mapped_column(
        Enum(ExperimentReproduction, values_callable=lambda e: [m.value for m in e]),
        default=ExperimentReproduction.INCONCLUSIVE,
    )
    authorized_by: Mapped[str | None] = mapped_column(String(200))
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    output_excerpt: Mapped[str] = mapped_column(Text, default="")
    stderr_excerpt: Mapped[str] = mapped_column(Text, default="")
    exit_code: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    environment: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------------------
# Agent execution / model usage telemetry
# ---------------------------------------------------------------------------

class AgentExecution(Base, TimestampMixin):
    __tablename__ = "agent_executions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    investigation_id: Mapped[str] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    node: Mapped[str] = mapped_column(String(80), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), default="optimized")  # baseline|optimized
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    investigation: Mapped[Investigation] = relationship(back_populates="executions")


class ModelUsage(Base, TimestampMixin):
    __tablename__ = "model_usage"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str | None] = mapped_column(
        ForeignKey("investigations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer)   # None => unavailable
    output_tokens: Mapped[int | None] = mapped_column(Integer)  # None => unavailable
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------------------------------------------------------------------
# Benchmarking
# ---------------------------------------------------------------------------

class BenchmarkRun(Base, TimestampMixin):
    __tablename__ = "benchmark_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(200), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # baseline|optimized
    iteration: Mapped[int] = mapped_column(Integer, default=0)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, default=False)

    latency_ms: Mapped[float | None] = mapped_column(Float)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    tool_invocations: Mapped[int] = mapped_column(Integer, default=0)
    failed_tool_invocations: Mapped[int] = mapped_column(Integer, default=0)
    repeated_tool_invocations: Mapped[int] = mapped_column(Integer, default=0)
    model_calls: Mapped[int] = mapped_column(Integer, default=0)

    correct_root_cause: Mapped[bool | None] = mapped_column(Boolean)  # vs ground truth
    reproduction_success: Mapped[bool | None] = mapped_column(Boolean)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class AuditLog(Base):
    """Security-relevant action audit trail."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(200), default="system")
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target: Mapped[str] = mapped_column(String(300), default="")
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
