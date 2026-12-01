"""ORM models.

Every tenant-owned table carries ``tenant_id``. Association tables use composite foreign keys
``(tenant_id, <parent>_id) -> parent(tenant_id, id)`` so the database itself refuses to link
records that belong to different tenants, independent of application checks.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

ROLES = ("owner", "admin", "compliance_manager", "contributor", "auditor_readonly")
CONTROL_STATUSES = ("not_started", "in_progress", "implemented", "not_applicable")
EVIDENCE_STATUSES = ("pending_review", "accepted", "rejected")
EVIDENCE_KINDS = ("document", "screenshot", "config_export", "report", "log_extract", "link")
POLICY_STATUSES = ("draft", "in_review", "approved", "retired")
RISK_TREATMENTS = ("mitigate", "accept", "transfer", "avoid")
RISK_STATUSES = ("open", "in_treatment", "accepted", "closed")
LEVELS = ("low", "medium", "high", "critical")
DATA_CLASSES = ("public", "internal", "confidential", "restricted")
VENDOR_STATUSES = ("active", "onboarding", "offboarded")


def utcnow() -> datetime:
    return datetime.now(UTC)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)


def _owner_fk() -> Mapped[uuid.UUID | None]:
    return mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(63), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_users_tenant_email"),
        CheckConstraint(_in("role", ROLES), name="role"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ApiToken(Base):
    """Opaque bearer tokens. Only a SHA-256 digest is stored, never the token itself."""

    __tablename__ = "api_tokens"
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Framework(Base):
    """Global reference data (not tenant-scoped)."""

    __tablename__ = "frameworks"
    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    scope: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    requirements: Mapped[list["Requirement"]] = relationship(
        back_populates="framework", order_by="Requirement.sort_order"
    )


class Requirement(Base):
    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("framework_id", "ref", name="uq_requirements_framework_ref"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    framework_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("frameworks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ref: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    framework: Mapped[Framework] = relationship(back_populates="requirements")


class Control(Timestamped, Base):
    __tablename__ = "controls"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_controls_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_controls_tenant_id"),
        CheckConstraint(_in("status", CONTROL_STATUSES), name="status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    domain: Mapped[str] = mapped_column(String(100), nullable=False, default="General")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="not_started")
    owner_id: Mapped[uuid.UUID | None] = _owner_fk()
    implementation_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    na_justification: Mapped[str] = mapped_column(Text, nullable=False, default="")
    review_frequency_days: Mapped[int] = mapped_column(Integer, nullable=False, default=365)
    last_reviewed_at: Mapped[date | None] = mapped_column(Date)

    mappings: Mapped[list["ControlMapping"]] = relationship(
        back_populates="control", cascade="all, delete-orphan"
    )


class ControlMapping(Base):
    """Crosswalk row: one tenant control satisfies (part of) one framework requirement."""

    __tablename__ = "control_mappings"
    __table_args__ = (
        UniqueConstraint("control_id", "requirement_id", name="uq_control_mappings_pair"),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"], ["controls.tenant_id", "controls.id"], ondelete="CASCADE"
        ),
        Index("ix_control_mappings_tenant_requirement", "tenant_id", "requirement_id"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    control: Mapped[Control] = relationship(back_populates="mappings")
    requirement: Mapped[Requirement] = relationship()


class Evidence(Timestamped, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_evidence_tenant_id"),
        CheckConstraint(_in("status", EVIDENCE_STATUSES), name="status"),
        CheckConstraint(_in("kind", EVIDENCE_KINDS), name="kind"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="document")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_review")
    source_url: Mapped[str | None] = mapped_column(String(2000))
    file_name: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(120))
    file_size: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    storage_key: Mapped[str | None] = mapped_column(String(500))
    collected_on: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date | None] = mapped_column(Date)
    uploaded_by: Mapped[uuid.UUID | None] = _owner_fk()
    reviewed_by: Mapped[uuid.UUID | None] = _owner_fk()
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_comment: Mapped[str] = mapped_column(Text, nullable=False, default="")

    links: Mapped[list["EvidenceControl"]] = relationship(cascade="all, delete-orphan")


def _link_table(name: str, parent: str, parent_table: str) -> tuple[Any, ...]:
    return (
        ForeignKeyConstraint(
            ["tenant_id", f"{parent}_id"],
            [f"{parent_table}.tenant_id", f"{parent_table}.id"],
            ondelete="CASCADE",
            name=f"fk_{name}_{parent}",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "control_id"],
            ["controls.tenant_id", "controls.id"],
            ondelete="CASCADE",
            name=f"fk_{name}_control",
        ),
        Index(f"ix_{name}_control", "control_id"),
    )


class EvidenceControl(Base):
    __tablename__ = "evidence_controls"
    __table_args__ = _link_table("evidence_controls", "evidence", "evidence")
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    evidence_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)


class Policy(Timestamped, Base):
    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_policies_tenant_code"),
        UniqueConstraint("tenant_id", "id", name="uq_policies_tenant_id"),
        CheckConstraint(_in("status", POLICY_STATUSES), name="status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    owner_id: Mapped[uuid.UUID | None] = _owner_fk()
    last_edited_by: Mapped[uuid.UUID | None] = _owner_fk()
    approved_by: Mapped[uuid.UUID | None] = _owner_fk()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_review_date: Mapped[date | None] = mapped_column(Date)
    is_sample: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    links: Mapped[list["PolicyControl"]] = relationship(cascade="all, delete-orphan")
    versions: Mapped[list["PolicyVersion"]] = relationship(
        cascade="all, delete-orphan", order_by="PolicyVersion.version"
    )


class PolicyVersion(Base):
    """Immutable snapshot written each time a policy is approved."""

    __tablename__ = "policy_versions"
    __table_args__ = (
        UniqueConstraint("policy_id", "version", name="uq_policy_versions_policy_version"),
        ForeignKeyConstraint(
            ["tenant_id", "policy_id"], ["policies.tenant_id", "policies.id"], ondelete="CASCADE"
        ),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    policy_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[uuid.UUID | None] = _owner_fk()
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PolicyControl(Base):
    __tablename__ = "policy_controls"
    __table_args__ = _link_table("policy_controls", "policy", "policies")
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    policy_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)


class Risk(Timestamped, Base):
    __tablename__ = "risks"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ref", name="uq_risks_tenant_ref"),
        UniqueConstraint("tenant_id", "id", name="uq_risks_tenant_id"),
        CheckConstraint("likelihood BETWEEN 1 AND 5", name="likelihood"),
        CheckConstraint("impact BETWEEN 1 AND 5", name="impact"),
        CheckConstraint(_in("treatment", RISK_TREATMENTS), name="treatment"),
        CheckConstraint(_in("status", RISK_STATUSES), name="status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    ref: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="Security")
    likelihood: Mapped[int] = mapped_column(Integer, nullable=False)
    impact: Mapped[int] = mapped_column(Integer, nullable=False)
    residual_likelihood: Mapped[int | None] = mapped_column(Integer)
    residual_impact: Mapped[int | None] = mapped_column(Integer)
    treatment: Mapped[str] = mapped_column(String(32), nullable=False, default="mitigate")
    treatment_plan: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    owner_id: Mapped[uuid.UUID | None] = _owner_fk()
    due_date: Mapped[date | None] = mapped_column(Date)

    links: Mapped[list["RiskControl"]] = relationship(cascade="all, delete-orphan")

    @property
    def inherent_score(self) -> int:
        return self.likelihood * self.impact

    @property
    def residual_score(self) -> int | None:
        if self.residual_likelihood is None or self.residual_impact is None:
            return None
        return self.residual_likelihood * self.residual_impact


class RiskControl(Base):
    __tablename__ = "risk_controls"
    __table_args__ = _link_table("risk_controls", "risk", "risks")
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    risk_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    control_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)


class Vendor(Timestamped, Base):
    __tablename__ = "vendors"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_vendors_tenant_name"),
        CheckConstraint(_in("criticality", LEVELS), name="criticality"),
        CheckConstraint(_in("risk_rating", LEVELS), name="risk_rating"),
        CheckConstraint(_in("data_classification", DATA_CLASSES), name="data_classification"),
        CheckConstraint(_in("status", VENDOR_STATUSES), name="status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    service: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    website: Mapped[str | None] = mapped_column(String(300))
    criticality: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    risk_rating: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    data_classification: Mapped[str] = mapped_column(String(16), nullable=False, default="internal")
    processes_personal_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Contract flags are recorded facts supplied by the user, not legal conclusions.
    dpa_signed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    baa_signed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    assurance_reports: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    owner_id: Mapped[uuid.UUID | None] = _owner_fk()
    last_review_date: Mapped[date | None] = mapped_column(Date)
    next_review_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class AuditEvent(Base):
    """Append-only activity log. The API exposes no update or delete path for this table."""

    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_tenant_created", "tenant_id", "created_at"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    actor_id: Mapped[uuid.UUID | None] = _owner_fk()
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


TENANT_SCOPED_MODELS = (
    User,
    ApiToken,
    Control,
    ControlMapping,
    Evidence,
    EvidenceControl,
    Policy,
    PolicyVersion,
    PolicyControl,
    Risk,
    RiskControl,
    Vendor,
    AuditEvent,
)
