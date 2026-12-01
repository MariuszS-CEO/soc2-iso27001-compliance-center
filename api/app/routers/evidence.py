"""Evidence collection: upload, link to controls, review and download."""

import hashlib
import mimetypes
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import HttpUrl, TypeAdapter, ValidationError
from sqlalchemy import select

from app.config import get_settings
from app.deps import DbSession, Principal, get_scoped, require, validate_control_ids
from app.models import Evidence, EvidenceControl
from app.schemas import EvidenceKind, EvidenceOut, EvidenceReview, EvidenceStatus, EvidenceUpdate
from app.security import Permission
from app.services import audit
from app.services.gap import evidence_is_current, evidence_is_expired
from app.services.storage import get_storage, new_key

router = APIRouter(prefix="/evidence", tags=["evidence"])
Reader = Annotated[Principal, Depends(require(Permission.READ))]
Submitter = Annotated[Principal, Depends(require(Permission.SUBMIT_EVIDENCE))]
Reviewer = Annotated[Principal, Depends(require(Permission.REVIEW_EVIDENCE))]
_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]")


def to_evidence_out(e: Evidence, today: date | None = None) -> EvidenceOut:
    today = today or date.today()
    out = EvidenceOut.model_validate(e)
    out.control_ids = [link.control_id for link in e.links]
    out.is_expired = evidence_is_expired(e, today)
    out.is_current = evidence_is_current(e, today)
    return out


def _safe_name(name: str) -> str:
    base = PurePath(name.replace("\\", "/")).name
    return (_UNSAFE.sub("_", base).strip(" .") or "upload")[:200]


def _set_links(db: DbSession, e: Evidence, control_ids: list[uuid.UUID]) -> None:
    e.links.clear()
    db.flush()
    for cid in control_ids:
        e.links.append(EvidenceControl(tenant_id=e.tenant_id, control_id=cid))


@router.get("", response_model=list[EvidenceOut])
def list_evidence(
    principal: Reader,
    db: DbSession,
    status_: Annotated[EvidenceStatus | None, Query(alias="status")] = None,
    control_id: uuid.UUID | None = None,
    expired: bool | None = None,
    expiring_within_days: int | None = Query(None, ge=0, le=365),
) -> list[EvidenceOut]:
    q = select(Evidence).where(Evidence.tenant_id == principal.tenant_id)
    if status_:
        q = q.where(Evidence.status == status_)
    if control_id:
        q = q.join(EvidenceControl, EvidenceControl.evidence_id == Evidence.id).where(
            EvidenceControl.control_id == control_id
        )
    today = date.today()
    items = [to_evidence_out(e, today) for e in db.scalars(q.order_by(Evidence.collected_on.desc()))]
    if expired is not None:
        items = [i for i in items if i.is_expired == expired]
    if expiring_within_days is not None:
        horizon = today + timedelta(days=expiring_within_days)
        items = [i for i in items if i.valid_until and today <= i.valid_until <= horizon]
    return items


@router.post("", response_model=EvidenceOut, status_code=status.HTTP_201_CREATED)
async def submit_evidence(
    principal: Submitter,
    db: DbSession,
    title: Annotated[str, Form(min_length=1, max_length=300)],
    collected_on: Annotated[date, Form()],
    kind: Annotated[EvidenceKind, Form()] = "document",
    description: Annotated[str, Form(max_length=10000)] = "",
    valid_until: Annotated[date | None, Form()] = None,
    source_url: Annotated[str | None, Form(max_length=2000)] = None,
    control_ids: Annotated[list[uuid.UUID], Form()] = [],  # noqa: B006 - FastAPI copies defaults per request
    file: Annotated[UploadFile | None, File()] = None,
) -> EvidenceOut:
    settings = get_settings()
    if file is None and not source_url:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Provide a file or a source_url")
    if source_url:
        try:
            TypeAdapter(HttpUrl).validate_python(source_url)
        except ValidationError:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "source_url must be an http(s) URL"
            ) from None
    if valid_until and valid_until < collected_on:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "valid_until must not precede collected_on"
        )
    links = validate_control_ids(db, principal.tenant_id, control_ids)
    item = Evidence(
        tenant_id=principal.tenant_id,
        title=title,
        description=description,
        kind=kind,
        status="pending_review",
        source_url=source_url,
        collected_on=collected_on,
        valid_until=valid_until,
        uploaded_by=principal.user.id,
    )
    if file is not None:
        name = _safe_name(file.filename or "upload")
        ext = PurePath(name).suffix.lower()
        if ext not in settings.allowed_upload_extensions:
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"File type '{ext or 'none'}' is not allowed"
            )
        data = await file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, f"File exceeds {settings.max_upload_mb} MB"
            )
        if not data:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Uploaded file is empty")
        # Content type comes from the vetted extension, never from the client header.
        item.content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        item.file_name, item.file_size = name, len(data)
        item.sha256 = hashlib.sha256(data).hexdigest()
        item.storage_key = new_key(principal.tenant_id)
        get_storage().put(item.storage_key, data, item.content_type)
    db.add(item)
    db.flush()
    _set_links(db, item, links)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="evidence.submitted",
        entity_type="evidence",
        entity_id=item.id,
        detail={"title": title, "sha256": item.sha256, "controls": [str(c) for c in links]},
        ip_address=principal.ip_address,
    )
    db.commit()
    db.refresh(item)
    return to_evidence_out(item)


@router.get("/{evidence_id}", response_model=EvidenceOut)
def get_evidence(evidence_id: uuid.UUID, principal: Reader, db: DbSession) -> EvidenceOut:
    return to_evidence_out(get_scoped(db, Evidence, evidence_id, principal.tenant_id))


@router.patch("/{evidence_id}", response_model=EvidenceOut)
def update_evidence(
    evidence_id: uuid.UUID, body: EvidenceUpdate, principal: Submitter, db: DbSession
) -> EvidenceOut:
    item = get_scoped(db, Evidence, evidence_id, principal.tenant_id)
    if not principal.can(Permission.REVIEW_EVIDENCE) and (
        item.uploaded_by != principal.user.id or item.status != "pending_review"
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Contributors can only edit their own pending evidence"
        )
    changes = body.model_dump(exclude_unset=True)
    if "control_ids" in changes:
        _set_links(db, item, validate_control_ids(db, principal.tenant_id, changes.pop("control_ids") or []))
    for key, value in changes.items():
        setattr(item, key, value)
    if item.valid_until and item.valid_until < item.collected_on:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "valid_until must not precede collected_on"
        )
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="evidence.updated",
        entity_type="evidence",
        entity_id=item.id,
        detail=body.model_dump(mode="json", exclude_unset=True),
        ip_address=principal.ip_address,
    )
    db.commit()
    return to_evidence_out(item)


@router.post("/{evidence_id}/review", response_model=EvidenceOut)
def review_evidence(
    evidence_id: uuid.UUID, body: EvidenceReview, principal: Reviewer, db: DbSession
) -> EvidenceOut:
    item = get_scoped(db, Evidence, evidence_id, principal.tenant_id)
    if item.uploaded_by == principal.user.id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Segregation of duties: you cannot review your own evidence"
        )
    item.status, item.review_comment = body.decision, body.comment
    item.reviewed_by, item.reviewed_at = principal.user.id, datetime.now(UTC)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action=f"evidence.{body.decision}",
        entity_type="evidence",
        entity_id=item.id,
        detail={"comment": body.comment},
        ip_address=principal.ip_address,
    )
    db.commit()
    return to_evidence_out(item)


@router.get("/{evidence_id}/download", response_class=Response)
def download_evidence(evidence_id: uuid.UUID, principal: Reader, db: DbSession) -> Response:
    item = get_scoped(db, Evidence, evidence_id, principal.tenant_id)
    if not item.storage_key:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This evidence item has no stored file")
    data = get_storage().get(item.storage_key)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="evidence.downloaded",
        entity_type="evidence",
        entity_id=item.id,
        ip_address=principal.ip_address,
    )
    db.commit()
    return Response(
        content=data,
        media_type=item.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{item.file_name or "evidence"}"',
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{evidence_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_evidence(evidence_id: uuid.UUID, principal: Reviewer, db: DbSession) -> None:
    item = get_scoped(db, Evidence, evidence_id, principal.tenant_id)
    key = item.storage_key
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="evidence.deleted",
        entity_type="evidence",
        entity_id=item.id,
        detail={"title": item.title, "sha256": item.sha256},
        ip_address=principal.ip_address,
    )
    db.delete(item)
    db.commit()
    if key:
        get_storage().delete(key)
