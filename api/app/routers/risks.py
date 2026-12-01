"""Risk register (5x5 likelihood x impact) with treatment tracking and control linkage."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import DbSession, Principal, get_scoped, require, validate_control_ids, validate_user_id
from app.models import Risk, RiskControl
from app.schemas import RiskCreate, RiskOut, RiskStatus, RiskUpdate
from app.security import Permission
from app.services import audit
from app.services.reporting import risk_severity

router = APIRouter(prefix="/risks", tags=["risks"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Manager = Annotated[Principal, Depends(require(Permission.MANAGE_RISKS))]


def _out(r: Risk) -> RiskOut:
    out = RiskOut.model_validate(r)
    out.severity = risk_severity(r.inherent_score)  # type: ignore[assignment]
    out.control_ids = [link.control_id for link in r.links]
    return out


def _set_links(db: DbSession, r: Risk, control_ids: list[uuid.UUID]) -> None:
    r.links.clear()
    db.flush()
    for cid in control_ids:
        r.links.append(RiskControl(tenant_id=r.tenant_id, control_id=cid))


@router.get("", response_model=list[RiskOut])
def list_risks(
    principal: Reader,
    db: DbSession,
    status_: Annotated[RiskStatus | None, Query(alias="status")] = None,
    min_score: int = Query(1, ge=1, le=25),
) -> list[RiskOut]:
    q = select(Risk).where(Risk.tenant_id == principal.tenant_id)
    if status_:
        q = q.where(Risk.status == status_)
    risks = [r for r in db.scalars(q) if r.inherent_score >= min_score]
    return [_out(r) for r in sorted(risks, key=lambda r: (-r.inherent_score, r.ref))]


@router.post("", response_model=RiskOut, status_code=status.HTTP_201_CREATED)
def create_risk(body: RiskCreate, principal: Manager, db: DbSession) -> RiskOut:
    validate_user_id(db, principal.tenant_id, body.owner_id)
    links = validate_control_ids(db, principal.tenant_id, body.control_ids)
    r = Risk(tenant_id=principal.tenant_id, **body.model_dump(exclude={"control_ids"}))
    db.add(r)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Risk ref '{body.ref}' already exists") from None
    _set_links(db, r, links)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="risk.created",
        entity_type="risk",
        entity_id=r.id,
        detail={"ref": r.ref, "score": r.inherent_score},
        ip_address=principal.ip_address,
    )
    db.commit()
    return _out(r)


@router.get("/{risk_id}", response_model=RiskOut)
def get_risk(risk_id: uuid.UUID, principal: Reader, db: DbSession) -> RiskOut:
    return _out(get_scoped(db, Risk, risk_id, principal.tenant_id))


@router.patch("/{risk_id}", response_model=RiskOut)
def update_risk(risk_id: uuid.UUID, body: RiskUpdate, principal: Manager, db: DbSession) -> RiskOut:
    r = get_scoped(db, Risk, risk_id, principal.tenant_id)
    changes = body.model_dump(exclude_unset=True)
    if "owner_id" in changes:
        validate_user_id(db, principal.tenant_id, changes["owner_id"])
    if "control_ids" in changes:
        _set_links(db, r, validate_control_ids(db, principal.tenant_id, changes.pop("control_ids") or []))
    for key, value in changes.items():
        setattr(r, key, value)
    if r.status == "accepted" and not r.treatment_plan.strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Risk acceptance requires a documented rationale"
        )
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="risk.updated",
        entity_type="risk",
        entity_id=r.id,
        detail=body.model_dump(mode="json", exclude_unset=True),
        ip_address=principal.ip_address,
    )
    db.commit()
    return _out(r)


@router.delete("/{risk_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_risk(risk_id: uuid.UUID, principal: Manager, db: DbSession) -> None:
    r = get_scoped(db, Risk, risk_id, principal.tenant_id)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="risk.deleted",
        entity_type="risk",
        entity_id=r.id,
        detail={"ref": r.ref},
        ip_address=principal.ip_address,
    )
    db.delete(r)
    db.commit()
