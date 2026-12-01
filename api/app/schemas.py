"""Request/response contracts. These models drive validation and the OpenAPI document."""

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, field_validator, model_validator

from app.security import validate_password_strength

Role = Literal["owner", "admin", "compliance_manager", "contributor", "auditor_readonly"]
ControlStatus = Literal["not_started", "in_progress", "implemented", "not_applicable"]
EvidenceStatus = Literal["pending_review", "accepted", "rejected"]
EvidenceKind = Literal["document", "screenshot", "config_export", "report", "log_extract", "link"]
PolicyStatus = Literal["draft", "in_review", "approved", "retired"]
Treatment = Literal["mitigate", "accept", "transfer", "avoid"]
RiskStatus = Literal["open", "in_treatment", "accepted", "closed"]
Level = Literal["low", "medium", "high", "critical"]
DataClass = Literal["public", "internal", "confidential", "restricted"]
VendorStatus = Literal["active", "onboarding", "offboarded"]
GapStatus = Literal["implemented", "partial", "missing", "not_applicable"]
Score = Field(ge=1, le=5)


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- auth & users -----------------------------------------------------------------------------
class LoginRequest(BaseModel):
    tenant: str = Field(min_length=2, max_length=63, description="Tenant slug")
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth token type, not a secret
    expires_at: datetime


class TenantOut(ORM):
    id: uuid.UUID
    name: str
    slug: str


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    is_active: bool
    last_login_at: datetime | None = None


class MeOut(BaseModel):
    user: UserOut
    tenant: TenantOut
    permissions: list[str]


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    role: Role
    password: str = Field(min_length=12, max_length=256)

    @field_validator("password")
    @classmethod
    def _strong(cls, v: str) -> str:
        validate_password_strength(v)
        return v


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Role | None = None
    is_active: bool | None = None


# --- frameworks & controls --------------------------------------------------------------------
class RequirementOut(ORM):
    id: uuid.UUID
    ref: str
    title: str
    category: str


class FrameworkOut(ORM):
    id: uuid.UUID
    code: str
    name: str
    version: str
    scope: str
    requirement_count: int = 0


class MappingOut(BaseModel):
    requirement_id: uuid.UUID
    framework: str
    ref: str
    title: str


class ControlBase(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    domain: str = Field(default="General", max_length=100)
    review_frequency_days: int = Field(default=365, ge=1, le=3650)


class ControlCreate(ControlBase):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    owner_id: uuid.UUID | None = None
    requirement_ids: list[uuid.UUID] = []


class ControlUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    domain: str | None = Field(default=None, max_length=100)
    status: ControlStatus | None = None
    owner_id: uuid.UUID | None = None
    implementation_notes: str | None = None
    na_justification: str | None = None
    review_frequency_days: int | None = Field(default=None, ge=1, le=3650)
    last_reviewed_at: date | None = None


class ControlOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    description: str
    domain: str
    status: ControlStatus
    owner_id: uuid.UUID | None
    owner_name: str | None = None
    implementation_notes: str
    na_justification: str
    review_frequency_days: int
    last_reviewed_at: date | None
    review_overdue: bool = False
    gap_status: GapStatus = "missing"
    frameworks: list[str] = []
    evidence_count: int = 0
    updated_at: datetime


class ControlDetail(ControlOut):
    mappings: list[MappingOut] = []
    evidence: list["EvidenceOut"] = []
    policy_ids: list[uuid.UUID] = []
    risk_ids: list[uuid.UUID] = []


class MappingUpdate(BaseModel):
    requirement_ids: list[uuid.UUID]


# --- evidence ---------------------------------------------------------------------------------
class EvidenceOut(ORM):
    id: uuid.UUID
    title: str
    description: str
    kind: EvidenceKind
    status: EvidenceStatus
    source_url: str | None
    file_name: str | None
    content_type: str | None
    file_size: int | None
    sha256: str | None
    collected_on: date
    valid_until: date | None
    is_expired: bool = False
    is_current: bool = False
    uploaded_by: uuid.UUID | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_comment: str
    control_ids: list[uuid.UUID] = []
    created_at: datetime


class EvidenceUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    valid_until: date | None = None
    control_ids: list[uuid.UUID] | None = None


class EvidenceReview(BaseModel):
    decision: Literal["accepted", "rejected"]
    comment: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def _reject_needs_reason(self) -> "EvidenceReview":
        if self.decision == "rejected" and not self.comment.strip():
            raise ValueError("A comment is required when rejecting evidence")
        return self


# --- policies ---------------------------------------------------------------------------------
class PolicyCreate(BaseModel):
    code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    title: str = Field(min_length=1, max_length=300)
    body: str = ""
    owner_id: uuid.UUID | None = None
    next_review_date: date | None = None
    control_ids: list[uuid.UUID] = []


class PolicyUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = None
    owner_id: uuid.UUID | None = None
    next_review_date: date | None = None
    control_ids: list[uuid.UUID] | None = None


class PolicyOut(ORM):
    id: uuid.UUID
    code: str
    title: str
    status: PolicyStatus
    version: int
    owner_id: uuid.UUID | None
    last_edited_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    next_review_date: date | None
    review_overdue: bool = False
    is_sample: bool
    control_ids: list[uuid.UUID] = []
    updated_at: datetime


class PolicyDetail(PolicyOut):
    body: str


class PolicyVersionOut(ORM):
    version: int
    body: str
    approved_by: uuid.UUID | None
    approved_at: datetime


# --- risks ------------------------------------------------------------------------------------
class RiskBase(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    category: str = Field(default="Security", max_length=100)
    likelihood: int = Score
    impact: int = Score
    residual_likelihood: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    treatment: Treatment = "mitigate"
    treatment_plan: str = ""
    status: RiskStatus = "open"
    owner_id: uuid.UUID | None = None
    due_date: date | None = None


class RiskCreate(RiskBase):
    ref: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    control_ids: list[uuid.UUID] = []


class RiskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    category: str | None = None
    likelihood: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    residual_likelihood: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    treatment: Treatment | None = None
    treatment_plan: str | None = None
    status: RiskStatus | None = None
    owner_id: uuid.UUID | None = None
    due_date: date | None = None
    control_ids: list[uuid.UUID] | None = None


class RiskOut(ORM, RiskBase):
    id: uuid.UUID
    ref: str
    inherent_score: int
    residual_score: int | None
    severity: Level = "low"
    control_ids: list[uuid.UUID] = []
    updated_at: datetime


# --- vendors ----------------------------------------------------------------------------------
class VendorBase(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    service: str = Field(default="", max_length=300)
    website: HttpUrl | None = None
    criticality: Level = "medium"
    risk_rating: Level = "medium"
    data_classification: DataClass = "internal"
    processes_personal_data: bool = False
    dpa_signed: bool = Field(
        default=False, description="Recorded fact supplied by the user; not legal advice"
    )
    baa_signed: bool = False
    assurance_reports: str = Field(default="", max_length=300)
    status: VendorStatus = "active"
    owner_id: uuid.UUID | None = None
    last_review_date: date | None = None
    next_review_date: date | None = None
    notes: str = ""


class VendorCreate(VendorBase):
    pass


class VendorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    service: str | None = None
    website: HttpUrl | None = None
    criticality: Level | None = None
    risk_rating: Level | None = None
    data_classification: DataClass | None = None
    processes_personal_data: bool | None = None
    dpa_signed: bool | None = None
    baa_signed: bool | None = None
    assurance_reports: str | None = None
    status: VendorStatus | None = None
    owner_id: uuid.UUID | None = None
    last_review_date: date | None = None
    next_review_date: date | None = None
    notes: str | None = None


class VendorOut(ORM):
    id: uuid.UUID
    name: str
    service: str
    website: str | None
    criticality: Level
    risk_rating: Level
    data_classification: DataClass
    processes_personal_data: bool
    dpa_signed: bool
    baa_signed: bool
    assurance_reports: str
    status: VendorStatus
    owner_id: uuid.UUID | None
    last_review_date: date | None
    next_review_date: date | None
    review_overdue: bool = False
    dpa_missing: bool = False
    notes: str
    updated_at: datetime


# --- analytics ---------------------------------------------------------------------------------
class AuditEventOut(ORM):
    id: uuid.UUID
    actor_id: uuid.UUID | None
    action: str
    entity_type: str
    entity_id: str | None
    detail: dict[str, Any]
    ip_address: str | None
    created_at: datetime


ControlDetail.model_rebuild()
