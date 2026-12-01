"""Reference data sync, tenant provisioning and the fictional sample tenant loader."""

import hashlib
import json
import mimetypes
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Control,
    ControlMapping,
    Evidence,
    EvidenceControl,
    Framework,
    Policy,
    PolicyControl,
    PolicyVersion,
    Requirement,
    Risk,
    RiskControl,
    Tenant,
    User,
    Vendor,
)
from app.security import hash_password
from app.services.storage import Storage, new_key

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def _data(name: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((DATA_DIR / name).read_text("utf-8"))
    return payload


def sync_frameworks(db: Session) -> int:
    """Idempotently upsert the framework catalog. Returns the number of requirements."""
    count = 0
    for fw_data in _data("frameworks.json")["frameworks"]:
        fw = db.scalar(select(Framework).where(Framework.code == fw_data["code"]))
        if fw is None:
            fw = Framework(code=fw_data["code"])
            db.add(fw)
        fw.name, fw.version, fw.scope = fw_data["name"], fw_data["version"], fw_data["scope"]
        db.flush()
        existing = {
            r.ref: r for r in db.scalars(select(Requirement).where(Requirement.framework_id == fw.id))
        }
        for order, req in enumerate(fw_data["requirements"]):
            row = existing.get(req["ref"]) or Requirement(framework_id=fw.id, ref=req["ref"])
            row.title, row.category, row.sort_order = req["title"], req["category"], order
            db.add(row)
            count += 1
    db.flush()
    return count


def requirement_index(db: Session) -> dict[tuple[str, str], uuid.UUID]:
    rows = db.execute(
        select(Framework.code, Requirement.ref, Requirement.id).join(Requirement.framework)
    ).all()
    return {(code, ref): rid for code, ref, rid in rows}


def create_tenant(
    db: Session, *, name: str, slug: str, owner_email: str, owner_name: str, owner_password: str
) -> tuple[Tenant, User]:
    if not SLUG_RE.match(slug):
        raise ValueError("Tenant slug must be lowercase letters, digits and hyphens")
    if db.scalar(select(Tenant).where(Tenant.slug == slug)):
        raise ValueError(f"Tenant '{slug}' already exists")
    tenant = Tenant(name=name, slug=slug)
    db.add(tenant)
    db.flush()
    owner = User(
        tenant_id=tenant.id,
        email=owner_email.lower(),
        full_name=owner_name,
        password_hash=hash_password(owner_password),
        role="owner",
    )
    db.add(owner)
    db.flush()
    return tenant, owner


def install_control_library(db: Session, tenant_id: uuid.UUID) -> int:
    """Copy the starter common-control library (with its crosswalk) into a tenant. Idempotent."""
    index = requirement_index(db)
    existing = set(db.scalars(select(Control.code).where(Control.tenant_id == tenant_id)))
    created = 0
    for item in _data("control_library.json")["controls"]:
        if item["code"] in existing:
            continue
        control = Control(
            tenant_id=tenant_id,
            code=item["code"],
            title=item["title"],
            description=item["description"],
            domain=item["domain"],
            review_frequency_days=item["review_frequency_days"],
        )
        db.add(control)
        db.flush()
        for fw_code, refs in item["mappings"].items():
            for ref in refs:
                db.add(
                    ControlMapping(
                        tenant_id=tenant_id, control_id=control.id, requirement_id=index[(fw_code, ref)]
                    )
                )
        created += 1
    db.flush()
    return created


def _policy_body(title: str, controls: list[Control]) -> str:
    lines = [
        f"# {title}",
        "",
        "> SAMPLE POLICY for Brightpath Cloud (sample), a fictional company. Adapt before use.",
        "",
        "## Purpose",
        f"Define the minimum requirements Brightpath Cloud applies for {title.lower()}.",
        "",
        "## Scope",
        "All workforce members, production systems and customer data processed by the platform.",
        "",
        "## Requirements",
        *[f"- **{c.code}** {c.title}: {c.description}" for c in controls],
        "",
        "## Exceptions",
        "Exceptions require a documented risk acceptance approved by the security owner.",
        "",
        "## Review",
        "This document is reviewed at least annually and after significant change.",
    ]
    return "\n".join(lines)


def load_sample(
    db: Session, sample_dir: Path, storage: Storage, password: str, today: date | None = None
) -> Tenant:
    """Create the fictional Brightpath tenant. Raises if it already exists."""
    today = today or date.today()
    now = datetime.now(UTC)
    data = json.loads((sample_dir / "brightpath_sample.json").read_text("utf-8"))
    sync_frameworks(db)
    users_data = data["users"]
    owner_data = next(u for u in users_data if u["role"] == "owner")
    tenant, owner = create_tenant(
        db,
        name=data["tenant"]["name"],
        slug=data["tenant"]["slug"],
        owner_email=owner_data["email"],
        owner_name=owner_data["full_name"],
        owner_password=password,
    )
    tid = tenant.id
    users = {owner_data["key"]: owner}
    shared_hash = hash_password(password)
    for u in users_data:
        if u is owner_data:
            continue
        user = User(
            tenant_id=tid,
            email=u["email"],
            full_name=u["full_name"],
            password_hash=shared_hash,
            role=u["role"],
        )
        db.add(user)
        users[u["key"]] = user
    db.flush()

    def uid(key: str | None) -> uuid.UUID | None:
        return users[key].id if key else None

    def day(offset: int | None) -> date | None:
        return today + timedelta(days=offset) if offset is not None else None

    install_control_library(db, tid)
    controls = {c.code: c for c in db.scalars(select(Control).where(Control.tenant_id == tid))}
    for code, spec in data["controls"].items():
        c = controls[code]
        c.status, c.owner_id = spec[0], uid(spec[1])
        c.last_reviewed_at = day(-spec[2]) if spec[2] is not None else None
        if len(spec) > 3:
            c.na_justification = spec[3]

    manager, reviewer = users["marcus"], users["olivia"]
    for ev in data["evidence"]:
        collected = today - timedelta(days=ev["collected"])
        item = Evidence(
            tenant_id=tid,
            title=ev["title"],
            kind=ev["kind"],
            status=ev["status"],
            description="Sample evidence (fictional).",
            source_url=ev.get("url"),
            collected_on=collected,
            valid_until=collected + timedelta(days=ev["valid_days"]),
            uploaded_by=controls[ev["controls"][0]].owner_id or manager.id,
        )
        if ev.get("file"):
            raw = (sample_dir / ev["file"]).read_bytes()
            item.file_name = Path(ev["file"]).name
            item.content_type = mimetypes.guess_type(item.file_name)[0] or "application/octet-stream"
            item.file_size, item.sha256 = len(raw), hashlib.sha256(raw).hexdigest()
            item.storage_key = new_key(tid)
            storage.put(item.storage_key, raw, item.content_type)
        if ev["status"] != "pending_review":
            # Segregation of duties: nobody reviews their own submission.
            item.reviewed_by = manager.id if item.uploaded_by != manager.id else reviewer.id
            item.reviewed_at = now
            item.review_comment = ev.get("comment", "Reviewed against control description.")
        db.add(item)
        db.flush()
        for code in ev["controls"]:
            db.add(EvidenceControl(tenant_id=tid, evidence_id=item.id, control_id=controls[code].id))

    for p in data["policies"]:
        linked = [controls[c] for c in p["controls"]]
        policy = Policy(
            tenant_id=tid,
            code=p["code"],
            title=p["title"],
            status=p["status"],
            version=p["version"],
            body=_policy_body(p["title"], linked),
            owner_id=uid(p["owner"]),
            last_edited_by=manager.id,
            next_review_date=day(p["review_in"]),
            is_sample=True,
        )
        if p["status"] == "approved":
            policy.approved_by, policy.approved_at = reviewer.id, now
        db.add(policy)
        db.flush()
        if p["status"] == "approved":
            db.add(
                PolicyVersion(
                    tenant_id=tid,
                    policy_id=policy.id,
                    version=policy.version,
                    body=policy.body,
                    approved_by=reviewer.id,
                    approved_at=now,
                )
            )
        for c in linked:
            db.add(PolicyControl(tenant_id=tid, policy_id=policy.id, control_id=c.id))

    for r in data["risks"]:
        risk = Risk(
            tenant_id=tid,
            ref=r["ref"],
            title=r["title"],
            category=r["category"],
            likelihood=r["l"],
            impact=r["i"],
            residual_likelihood=r.get("rl"),
            residual_impact=r.get("ri"),
            treatment=r["treatment"],
            treatment_plan=r["plan"],
            status=r["status"],
            owner_id=uid(r["owner"]),
            due_date=day(r["due_in"]),
            description="Sample risk scenario (fictional).",
        )
        db.add(risk)
        db.flush()
        for code in r["controls"]:
            db.add(RiskControl(tenant_id=tid, risk_id=risk.id, control_id=controls[code].id))

    for v in data["vendors"]:
        db.add(
            Vendor(
                tenant_id=tid,
                name=v["name"],
                service=v["service"],
                criticality=v["criticality"],
                risk_rating=v["risk"],
                data_classification=v["data"],
                processes_personal_data=v["pd"],
                dpa_signed=v["dpa"],
                baa_signed=v["baa"],
                assurance_reports=v["assurance"],
                status=v["status"],
                owner_id=uid(v["owner"]),
                last_review_date=day(v["last"]),
                next_review_date=day(v["next"]),
                notes="Sample vendor (fictional).",
            )
        )
    db.flush()
    return tenant
