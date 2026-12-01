"""Multi-tenant isolation: one tenant can never read or modify another tenant's data."""

import io
import uuid
from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError

from app.db import Base
from app.models import TENANT_SCOPED_MODELS, Control, EvidenceControl

API = "/api/v1"
GLOBAL_TABLES = {"tenants", "frameworks", "requirements"}


def test_every_tenant_owned_table_has_tenant_id():
    for name, table in Base.metadata.tables.items():
        if name in GLOBAL_TABLES:
            continue
        assert "tenant_id" in table.c, f"{name} is missing tenant_id"
        assert not table.c.tenant_id.nullable
    assert {m.__tablename__ for m in TENANT_SCOPED_MODELS} == set(Base.metadata.tables) - GLOBAL_TABLES


@pytest.fixture
def two_tenants(client, make_tenant):
    a, b = make_tenant("a"), make_tenant("b")
    h = a.h("owner")
    ctl = a.first_control("AC-01")
    ev = client.post(
        f"{API}/evidence",
        headers=a.h("contributor"),
        data={"title": "A secret", "collected_on": str(date.today()), "control_ids": [ctl["id"]]},
        files={"file": ("a.txt", io.BytesIO(b"tenant-a-only"), "text/plain")},
    ).json()
    pol = client.post(
        f"{API}/policies", json={"code": "P-1", "title": "A policy", "body": "x"}, headers=h
    ).json()
    risk = client.post(
        f"{API}/risks", json={"ref": "R-1", "title": "A risk", "likelihood": 2, "impact": 2}, headers=h
    ).json()
    ven = client.post(f"{API}/vendors", json={"name": "A vendor"}, headers=h).json()
    return (
        a,
        b,
        {
            "controls": ctl["id"],
            "evidence": ev["id"],
            "policies": pol["id"],
            "risks": risk["id"],
            "vendors": ven["id"],
        },
    )


@pytest.mark.parametrize("kind", ["controls", "evidence", "policies", "risks", "vendors"])
def test_cross_tenant_read_write_delete_is_404(client, two_tenants, kind):
    a, b, ids = two_tenants
    path = f"{API}/{kind}/{ids[kind]}"
    assert client.get(path, headers=a.h("owner")).status_code == 200
    assert client.get(path, headers=b.h("owner")).status_code == 404
    assert client.patch(path, json={}, headers=b.h("owner")).status_code == 404
    assert client.delete(path, headers=b.h("owner")).status_code in (404, 405)
    listed = {i["id"] for i in client.get(f"{API}/{kind}", headers=b.h("owner")).json()}
    assert ids[kind] not in listed


def test_cross_tenant_download_review_and_links(client, two_tenants):
    a, b, ids = two_tenants
    assert client.get(f"{API}/evidence/{ids['evidence']}/download", headers=b.h("owner")).status_code == 404
    review = client.post(
        f"{API}/evidence/{ids['evidence']}/review", json={"decision": "accepted"}, headers=b.h("owner")
    )
    assert review.status_code == 404
    # B cannot attach its records to A's control, nor assign A's users as owners.
    linked = client.post(
        f"{API}/risks",
        headers=b.h("owner"),
        json={"ref": "R-X", "title": "x", "likelihood": 1, "impact": 1, "control_ids": [ids["controls"]]},
    )
    assert linked.status_code == 422
    owner = client.post(
        f"{API}/vendors", json={"name": "x", "owner_id": str(a.users["owner"])}, headers=b.h("owner")
    )
    assert owner.status_code == 422
    assert (
        client.patch(
            f"{API}/users/{a.users['contributor']}", json={"full_name": "pwn"}, headers=b.h("owner")
        ).status_code
        == 404
    )


def test_dashboards_and_audit_logs_are_scoped(client, two_tenants):
    a, b, _ = two_tenants
    da = client.get(f"{API}/dashboard", headers=a.h("owner")).json()
    db_ = client.get(f"{API}/dashboard", headers=b.h("owner")).json()
    assert da["evidence"]["total"] == 1 and db_["evidence"]["total"] == 0
    assert da["vendors"]["active"] == 1 and db_["vendors"]["active"] == 0
    events = client.get(f"{API}/audit-events", headers=b.h("owner")).json()["items"]
    assert all(e["detail"].get("title") != "A secret" for e in events)


def test_database_rejects_cross_tenant_links(db, two_tenants):
    a, b, ids = two_tenants
    a_control = db.get(Control, uuid.UUID(ids["controls"]))
    assert a_control.tenant_id == a.id
    db.add(EvidenceControl(tenant_id=b.id, evidence_id=uuid.UUID(ids["evidence"]), control_id=a_control.id))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
