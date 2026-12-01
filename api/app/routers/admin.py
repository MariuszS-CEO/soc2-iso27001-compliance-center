"""Tenant user administration and the audit trail."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.deps import DbSession, Principal, get_scoped, require
from app.models import AuditEvent, User
from app.schemas import AuditEventOut, Page, UserCreate, UserOut, UserUpdate
from app.security import Permission, hash_password
from app.services import audit

router = APIRouter(tags=["administration"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Admin = Annotated[Principal, Depends(require(Permission.MANAGE_USERS))]


@router.get("/users", response_model=list[UserOut])
def list_users(principal: Reader, db: DbSession) -> list[User]:
    return list(
        db.scalars(select(User).where(User.tenant_id == principal.tenant_id).order_by(User.full_name))
    )


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, principal: Admin, db: DbSession) -> User:
    if body.role == "owner" and principal.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can grant the owner role")
    user = User(
        tenant_id=principal.tenant_id,
        email=body.email.lower(),
        full_name=body.full_name,
        role=body.role,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A user with this email already exists") from None
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        detail={"role": body.role},
        ip_address=principal.ip_address,
    )
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserUpdate, principal: Admin, db: DbSession) -> User:
    user = get_scoped(db, User, user_id, principal.tenant_id)
    changes = body.model_dump(exclude_unset=True)
    touches_owner = user.role == "owner" or changes.get("role") == "owner"
    if touches_owner and principal.role != "owner":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can change owner accounts")
    if user.id == principal.user.id and ("role" in changes or changes.get("is_active") is False):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "You cannot change your own role or deactivate yourself"
        )
    if user.role == "owner" and (
        changes.get("role", "owner") != "owner" or changes.get("is_active") is False
    ):
        owners = db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.tenant_id == principal.tenant_id, User.role == "owner", User.is_active.is_(True))
        )
        if (owners or 0) <= 1:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "A tenant must keep at least one active owner")
    for key, value in changes.items():
        setattr(user, key, value)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="user.updated",
        entity_type="user",
        entity_id=user.id,
        detail=changes,
        ip_address=principal.ip_address,
    )
    db.commit()
    return user


@router.get("/audit-events", response_model=Page[AuditEventOut])
def list_audit_events(
    principal: Annotated[Principal, Depends(require(Permission.VIEW_AUDIT_LOG))],
    db: DbSession,
    entity_type: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Page[AuditEventOut]:
    q = select(AuditEvent).where(AuditEvent.tenant_id == principal.tenant_id)
    if entity_type:
        q = q.where(AuditEvent.entity_type == entity_type)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(AuditEvent.created_at.desc()).limit(limit).offset(offset)).all()
    return Page[AuditEventOut](
        items=[AuditEventOut.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )
