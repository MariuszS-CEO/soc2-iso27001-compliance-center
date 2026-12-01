"""Third-party (vendor) inventory and review tracking."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.deps import DbSession, Principal, get_scoped, require, validate_user_id
from app.models import Vendor
from app.schemas import Level, VendorCreate, VendorOut, VendorStatus, VendorUpdate
from app.security import Permission
from app.services import audit
from app.services.reporting import vendor_dpa_missing, vendor_review_overdue

router = APIRouter(prefix="/vendors", tags=["vendors"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Manager = Annotated[Principal, Depends(require(Permission.MANAGE_VENDORS))]


def _out(v: Vendor) -> VendorOut:
    out = VendorOut.model_validate(v)
    out.review_overdue = vendor_review_overdue(v, date.today())
    out.dpa_missing = vendor_dpa_missing(v)
    return out


def _values(data: dict[str, object]) -> dict[str, object]:
    if data.get("website") is not None:
        data["website"] = str(data["website"])
    return data


@router.get("", response_model=list[VendorOut])
def list_vendors(
    principal: Reader,
    db: DbSession,
    status_: Annotated[VendorStatus | None, Query(alias="status")] = None,
    criticality: Level | None = None,
) -> list[VendorOut]:
    q = select(Vendor).where(Vendor.tenant_id == principal.tenant_id)
    if status_:
        q = q.where(Vendor.status == status_)
    if criticality:
        q = q.where(Vendor.criticality == criticality)
    return [_out(v) for v in db.scalars(q.order_by(Vendor.name))]


@router.post("", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
def create_vendor(body: VendorCreate, principal: Manager, db: DbSession) -> VendorOut:
    validate_user_id(db, principal.tenant_id, body.owner_id)
    v = Vendor(tenant_id=principal.tenant_id, **_values(body.model_dump()))
    db.add(v)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Vendor '{body.name}' already exists") from None
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="vendor.created",
        entity_type="vendor",
        entity_id=v.id,
        detail={"name": v.name},
        ip_address=principal.ip_address,
    )
    db.commit()
    return _out(v)


@router.get("/{vendor_id}", response_model=VendorOut)
def get_vendor(vendor_id: uuid.UUID, principal: Reader, db: DbSession) -> VendorOut:
    return _out(get_scoped(db, Vendor, vendor_id, principal.tenant_id))


@router.patch("/{vendor_id}", response_model=VendorOut)
def update_vendor(vendor_id: uuid.UUID, body: VendorUpdate, principal: Manager, db: DbSession) -> VendorOut:
    v = get_scoped(db, Vendor, vendor_id, principal.tenant_id)
    changes = _values(body.model_dump(exclude_unset=True))
    if "owner_id" in changes:
        validate_user_id(db, principal.tenant_id, changes["owner_id"])  # type: ignore[arg-type]
    for key, value in changes.items():
        setattr(v, key, value)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="vendor.updated",
        entity_type="vendor",
        entity_id=v.id,
        detail=body.model_dump(mode="json", exclude_unset=True),
        ip_address=principal.ip_address,
    )
    db.commit()
    return _out(v)


@router.delete("/{vendor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vendor(vendor_id: uuid.UUID, principal: Manager, db: DbSession) -> None:
    v = get_scoped(db, Vendor, vendor_id, principal.tenant_id)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="vendor.deleted",
        entity_type="vendor",
        entity_id=v.id,
        detail={"name": v.name},
        ip_address=principal.ip_address,
    )
    db.delete(v)
    db.commit()
