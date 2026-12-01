"""Policy management with a draft -> in_review -> approved lifecycle and immutable approved versions."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import DbSession, Principal, get_scoped, require, validate_control_ids, validate_user_id
from app.models import Policy, PolicyControl, PolicyVersion
from app.schemas import PolicyCreate, PolicyDetail, PolicyOut, PolicyStatus, PolicyUpdate, PolicyVersionOut
from app.security import Permission
from app.services import audit
from app.services.reporting import policy_review_overdue

router = APIRouter(prefix="/policies", tags=["policies"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Manager = Annotated[Principal, Depends(require(Permission.MANAGE_POLICIES))]
Approver = Annotated[Principal, Depends(require(Permission.APPROVE_POLICIES))]


def _out[T: PolicyOut](p: Policy, model: type[T]) -> T:
    out = model.model_validate(p)
    out.control_ids = [link.control_id for link in p.links]
    out.review_overdue = policy_review_overdue(p, date.today())
    return out


def _set_links(db: DbSession, p: Policy, control_ids: list[uuid.UUID]) -> None:
    p.links.clear()
    db.flush()
    for cid in control_ids:
        p.links.append(PolicyControl(tenant_id=p.tenant_id, control_id=cid))


def _log(db: DbSession, principal: Principal, action: str, p: Policy) -> None:
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action=f"policy.{action}",
        entity_type="policy",
        entity_id=p.id,
        detail={"code": p.code, "version": p.version},
        ip_address=principal.ip_address,
    )


@router.get("", response_model=list[PolicyOut])
def list_policies(
    principal: Reader, db: DbSession, status_: Annotated[PolicyStatus | None, Query(alias="status")] = None
) -> list[PolicyOut]:
    q = select(Policy).where(Policy.tenant_id == principal.tenant_id)
    if status_:
        q = q.where(Policy.status == status_)
    return [_out(p, PolicyOut) for p in db.scalars(q.order_by(Policy.code))]


@router.post("", response_model=PolicyDetail, status_code=status.HTTP_201_CREATED)
def create_policy(body: PolicyCreate, principal: Manager, db: DbSession) -> PolicyDetail:
    validate_user_id(db, principal.tenant_id, body.owner_id)
    links = validate_control_ids(db, principal.tenant_id, body.control_ids)
    p = Policy(
        tenant_id=principal.tenant_id,
        code=body.code,
        title=body.title,
        body=body.body,
        owner_id=body.owner_id,
        next_review_date=body.next_review_date,
        last_edited_by=principal.user.id,
    )
    db.add(p)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Policy code '{body.code}' already exists") from None
    _set_links(db, p, links)
    _log(db, principal, "created", p)
    db.commit()
    return _out(p, PolicyDetail)


@router.get("/{policy_id}", response_model=PolicyDetail)
def get_policy(policy_id: uuid.UUID, principal: Reader, db: DbSession) -> PolicyDetail:
    return _out(get_scoped(db, Policy, policy_id, principal.tenant_id), PolicyDetail)


@router.patch("/{policy_id}", response_model=PolicyDetail)
def update_policy(
    policy_id: uuid.UUID, body: PolicyUpdate, principal: Manager, db: DbSession
) -> PolicyDetail:
    p = get_scoped(db, Policy, policy_id, principal.tenant_id)
    if p.status == "retired":
        raise HTTPException(status.HTTP_409_CONFLICT, "Retired policies are read-only")
    changes = body.model_dump(exclude_unset=True)
    if "owner_id" in changes:
        validate_user_id(db, principal.tenant_id, changes["owner_id"])
    if "control_ids" in changes:
        _set_links(db, p, validate_control_ids(db, principal.tenant_id, changes.pop("control_ids") or []))
    content_changed = any(k in changes and changes[k] != getattr(p, k) for k in ("title", "body"))
    for key, value in changes.items():
        setattr(p, key, value)
    if content_changed:
        if p.status == "approved":
            p.version += 1  # start the next revision; the approved text stays in policy_versions
        p.status, p.approved_by, p.approved_at = "draft", None, None
    p.last_edited_by = principal.user.id
    _log(db, principal, "updated", p)
    db.commit()
    return _out(p, PolicyDetail)


@router.post("/{policy_id}/submit", response_model=PolicyDetail)
def submit_policy(policy_id: uuid.UUID, principal: Manager, db: DbSession) -> PolicyDetail:
    p = get_scoped(db, Policy, policy_id, principal.tenant_id)
    if p.status != "draft":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only drafts can be submitted (status is {p.status})")
    if not p.body.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Policy body is empty")
    p.status = "in_review"
    _log(db, principal, "submitted", p)
    db.commit()
    return _out(p, PolicyDetail)


@router.post("/{policy_id}/approve", response_model=PolicyDetail)
def approve_policy(policy_id: uuid.UUID, principal: Approver, db: DbSession) -> PolicyDetail:
    p = get_scoped(db, Policy, policy_id, principal.tenant_id)
    if p.status != "in_review":
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Only policies in review can be approved (status is {p.status})"
        )
    if p.last_edited_by == principal.user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Segregation of duties: the last editor cannot approve")
    now = datetime.now(UTC)
    p.status, p.approved_by, p.approved_at = "approved", principal.user.id, now
    if p.next_review_date is None or p.next_review_date <= date.today():
        p.next_review_date = date.today() + timedelta(days=365)
    db.add(
        PolicyVersion(
            tenant_id=p.tenant_id,
            policy_id=p.id,
            version=p.version,
            body=p.body,
            approved_by=principal.user.id,
            approved_at=now,
        )
    )
    _log(db, principal, "approved", p)
    db.commit()
    return _out(p, PolicyDetail)


@router.post("/{policy_id}/retire", response_model=PolicyDetail)
def retire_policy(policy_id: uuid.UUID, principal: Manager, db: DbSession) -> PolicyDetail:
    p = get_scoped(db, Policy, policy_id, principal.tenant_id)
    p.status = "retired"
    _log(db, principal, "retired", p)
    db.commit()
    return _out(p, PolicyDetail)


@router.get("/{policy_id}/versions", response_model=list[PolicyVersionOut])
def list_versions(policy_id: uuid.UUID, principal: Reader, db: DbSession) -> list[PolicyVersion]:
    return list(get_scoped(db, Policy, policy_id, principal.tenant_id).versions)
