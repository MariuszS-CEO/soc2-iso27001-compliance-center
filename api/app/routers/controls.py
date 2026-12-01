"""Framework catalog, control management and the control-to-requirement crosswalk."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.deps import DbSession, Principal, get_scoped, require, validate_user_id
from app.models import (
    Control,
    ControlMapping,
    Evidence,
    EvidenceControl,
    Framework,
    PolicyControl,
    Requirement,
    RiskControl,
    User,
)
from app.routers.evidence import to_evidence_out
from app.schemas import (
    ControlCreate,
    ControlDetail,
    ControlOut,
    ControlStatus,
    ControlUpdate,
    FrameworkOut,
    GapStatus,
    MappingOut,
    MappingUpdate,
    RequirementOut,
)
from app.security import Permission
from app.services import audit
from app.services.gap import analyze
from app.services.reporting import control_review_overdue
from app.services.seed import install_control_library

router = APIRouter(tags=["controls"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Manager = Annotated[Principal, Depends(require(Permission.MANAGE_CONTROLS))]
Contributor = Annotated[Principal, Depends(require(Permission.UPDATE_OWNED_CONTROLS))]
OWNER_EDITABLE = {"status", "implementation_notes", "na_justification", "last_reviewed_at"}


@router.get("/frameworks", response_model=list[FrameworkOut])
def list_frameworks(_: Reader, db: DbSession) -> list[FrameworkOut]:
    rows = db.execute(
        select(Framework, func.count(Requirement.id))
        .outerjoin(Requirement)
        .group_by(Framework.id)
        .order_by(Framework.code)
    ).all()
    out = []
    for fw, n in rows:
        item = FrameworkOut.model_validate(fw)
        item.requirement_count = n
        out.append(item)
    return out


@router.get("/frameworks/{code}/requirements", response_model=list[RequirementOut])
def list_requirements(code: str, _: Reader, db: DbSession) -> list[Requirement]:
    fw = db.scalar(select(Framework).where(Framework.code == code.upper()))
    if fw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Framework not found")
    return list(fw.requirements)


def _build_outputs(db: DbSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, ControlOut]:
    today = date.today()
    gap = analyze(db, tenant_id, today)
    users = {u.id: u.full_name for u in db.scalars(select(User).where(User.tenant_id == tenant_id))}
    frameworks: dict[uuid.UUID, set[str]] = {}
    for cid, code in db.execute(
        select(ControlMapping.control_id, Framework.code)
        .join(Requirement, Requirement.id == ControlMapping.requirement_id)
        .join(Framework, Framework.id == Requirement.framework_id)
        .where(ControlMapping.tenant_id == tenant_id)
    ).all():
        frameworks.setdefault(cid, set()).add(code)
    out: dict[uuid.UUID, ControlOut] = {}
    for cid, g in gap.controls.items():
        item = ControlOut.model_validate(g.control)
        item.owner_name = users.get(g.control.owner_id) if g.control.owner_id else None
        item.gap_status = g.status  # type: ignore[assignment]
        item.evidence_count = g.total_evidence
        item.frameworks = sorted(frameworks.get(cid, set()))
        item.review_overdue = control_review_overdue(g.control, today)
        out[cid] = item
    return out


@router.get("/controls", response_model=list[ControlOut])
def list_controls(
    principal: Reader,
    db: DbSession,
    status_: Annotated[ControlStatus | None, Query(alias="status")] = None,
    gap_status: GapStatus | None = None,
    framework: str | None = None,
    owner_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=100),
) -> list[ControlOut]:
    items = list(_build_outputs(db, principal.tenant_id).values())
    if status_:
        items = [i for i in items if i.status == status_]
    if gap_status:
        items = [i for i in items if i.gap_status == gap_status]
    if framework:
        items = [i for i in items if framework.upper() in i.frameworks]
    if owner_id:
        items = [i for i in items if i.owner_id == owner_id]
    if q:
        needle = q.lower()
        items = [i for i in items if needle in i.code.lower() or needle in i.title.lower()]
    return items


@router.post("/controls", response_model=ControlOut, status_code=status.HTTP_201_CREATED)
def create_control(body: ControlCreate, principal: Manager, db: DbSession) -> ControlOut:
    validate_user_id(db, principal.tenant_id, body.owner_id)
    control = Control(
        tenant_id=principal.tenant_id,
        code=body.code,
        title=body.title,
        description=body.description,
        domain=body.domain,
        owner_id=body.owner_id,
        review_frequency_days=body.review_frequency_days,
    )
    db.add(control)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Control code '{body.code}' already exists") from None
    _replace_mappings(db, control, body.requirement_ids)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="control.created",
        entity_type="control",
        entity_id=control.id,
        detail={"code": control.code},
        ip_address=principal.ip_address,
    )
    db.commit()
    return _build_outputs(db, principal.tenant_id)[control.id]


@router.post("/controls/install-library", tags=["controls"])
def install_library(principal: Manager, db: DbSession) -> dict[str, int]:
    created = install_control_library(db, principal.tenant_id)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="control.library_installed",
        entity_type="control",
        detail={"created": created},
        ip_address=principal.ip_address,
    )
    db.commit()
    return {"created": created}


@router.get("/controls/{control_id}", response_model=ControlDetail)
def get_control(control_id: uuid.UUID, principal: Reader, db: DbSession) -> ControlDetail:
    control = get_scoped(db, Control, control_id, principal.tenant_id)
    base = _build_outputs(db, principal.tenant_id)[control.id]
    detail = ControlDetail(**base.model_dump())
    detail.mappings = [
        MappingOut(
            requirement_id=m.requirement_id,
            framework=m.requirement.framework.code,
            ref=m.requirement.ref,
            title=m.requirement.title,
        )
        for m in sorted(
            control.mappings, key=lambda m: (m.requirement.framework.code, m.requirement.sort_order)
        )
    ]
    evidence = db.scalars(
        select(Evidence)
        .join(EvidenceControl, EvidenceControl.evidence_id == Evidence.id)
        .where(EvidenceControl.control_id == control.id, Evidence.tenant_id == principal.tenant_id)
        .order_by(Evidence.collected_on.desc())
    ).all()
    detail.evidence = [to_evidence_out(e) for e in evidence]
    detail.policy_ids = list(
        db.scalars(select(PolicyControl.policy_id).where(PolicyControl.control_id == control.id))
    )
    detail.risk_ids = list(
        db.scalars(select(RiskControl.risk_id).where(RiskControl.control_id == control.id))
    )
    return detail


@router.patch("/controls/{control_id}", response_model=ControlOut)
def update_control(
    control_id: uuid.UUID, body: ControlUpdate, principal: Contributor, db: DbSession
) -> ControlOut:
    control = get_scoped(db, Control, control_id, principal.tenant_id)
    changes = body.model_dump(exclude_unset=True)
    if not principal.can(Permission.MANAGE_CONTROLS):
        if control.owner_id != principal.user.id:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Contributors can only update controls they own")
        forbidden = set(changes) - OWNER_EDITABLE
        if forbidden:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"Contributors cannot change: {', '.join(sorted(forbidden))}"
            )
    if "owner_id" in changes:
        validate_user_id(db, principal.tenant_id, changes["owner_id"])
    new_status = changes.get("status", control.status)
    justification = changes.get("na_justification", control.na_justification)
    if new_status == "not_applicable" and not (justification or "").strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A justification is required for not_applicable"
        )
    before = {k: str(getattr(control, k)) for k in changes}
    for key, value in changes.items():
        setattr(control, key, value)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="control.updated",
        entity_type="control",
        entity_id=control.id,
        detail={"before": before, "after": {k: str(v) for k, v in changes.items()}},
        ip_address=principal.ip_address,
    )
    db.commit()
    return _build_outputs(db, principal.tenant_id)[control.id]


def _replace_mappings(db: DbSession, control: Control, requirement_ids: list[uuid.UUID]) -> None:
    wanted = list(dict.fromkeys(requirement_ids))
    if wanted:
        found = set(db.scalars(select(Requirement.id).where(Requirement.id.in_(wanted))))
        if len(found) != len(wanted):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown requirement id(s)")
    control.mappings.clear()
    db.flush()
    for rid in wanted:
        control.mappings.append(ControlMapping(tenant_id=control.tenant_id, requirement_id=rid))


@router.put("/controls/{control_id}/mappings", response_model=ControlOut)
def set_mappings(control_id: uuid.UUID, body: MappingUpdate, principal: Manager, db: DbSession) -> ControlOut:
    control = get_scoped(db, Control, control_id, principal.tenant_id)
    _replace_mappings(db, control, body.requirement_ids)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="control.mappings_updated",
        entity_type="control",
        entity_id=control.id,
        detail={"count": len(body.requirement_ids)},
        ip_address=principal.ip_address,
    )
    db.commit()
    return _build_outputs(db, principal.tenant_id)[control.id]


@router.delete("/controls/{control_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_control(control_id: uuid.UUID, principal: Manager, db: DbSession) -> None:
    control = get_scoped(db, Control, control_id, principal.tenant_id)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="control.deleted",
        entity_type="control",
        entity_id=control.id,
        detail={"code": control.code},
        ip_address=principal.ip_address,
    )
    db.delete(control)
    db.commit()
