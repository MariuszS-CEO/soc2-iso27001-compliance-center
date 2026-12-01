"""Framework catalog, control management, crosswalk and evidence lifecycle."""

import hashlib
import io
from datetime import date, timedelta

from app.services.storage import LocalStorage, S3Storage

API = "/api/v1"


def _upload(client, headers, control_id, *, name="proof.txt", content=b"evidence bytes", **data):
    form = {"title": "Proof", "collected_on": str(date.today()), "control_ids": [control_id], **data}
    return client.post(
        f"{API}/evidence",
        headers=headers,
        data=form,
        files={"file": (name, io.BytesIO(content), "application/x-anything")},
    )


def test_framework_catalog(client, make_tenant):
    t = make_tenant()
    fws = {
        f["code"]: f["requirement_count"]
        for f in client.get(f"{API}/frameworks", headers=t.h("owner")).json()
    }
    assert fws == {"GDPR": 21, "ISO27001": 93, "NIST_CSF": 22, "SOC2": 38}
    iso = client.get(f"{API}/frameworks/iso27001/requirements", headers=t.h("owner")).json()
    assert iso[0]["ref"] == "A.5.1" and iso[-1]["ref"] == "A.8.34"


def test_starter_library_maps_every_requirement(client, make_tenant):
    t = make_tenant()
    controls = client.get(f"{API}/controls", headers=t.h("owner")).json()
    assert len(controls) == 34
    gaps = client.get(f"{API}/gaps", headers=t.h("owner")).json()
    for fw in gaps["frameworks"]:
        assert all(r["controls"] for r in fw["requirements"]), f"unmapped requirement in {fw['code']}"
    again = client.post(f"{API}/controls/install-library", headers=t.h("owner")).json()
    assert again == {"created": 0}


def test_control_crud_and_mappings(client, make_tenant):
    t = make_tenant()
    h = t.h("compliance_manager")
    reqs = client.get(f"{API}/frameworks/SOC2/requirements", headers=h).json()
    body = {"code": "CUS-01", "title": "Custom control", "requirement_ids": [reqs[0]["id"]]}
    created = client.post(f"{API}/controls", json=body, headers=h)
    assert created.status_code == 201 and created.json()["frameworks"] == ["SOC2"]
    assert client.post(f"{API}/controls", json=body, headers=h).status_code == 409
    cid = created.json()["id"]
    put = client.put(
        f"{API}/controls/{cid}/mappings", json={"requirement_ids": [r["id"] for r in reqs[:3]]}, headers=h
    )
    assert put.status_code == 200
    detail = client.get(f"{API}/controls/{cid}", headers=h).json()
    assert [m["ref"] for m in detail["mappings"]] == ["CC1.1", "CC1.2", "CC1.3"]
    na = client.patch(f"{API}/controls/{cid}", json={"status": "not_applicable"}, headers=h)
    assert na.status_code == 422
    na = client.patch(
        f"{API}/controls/{cid}", json={"status": "not_applicable", "na_justification": "No scope"}, headers=h
    )
    assert na.json()["gap_status"] == "not_applicable"
    assert client.delete(f"{API}/controls/{cid}", headers=h).status_code == 204


def test_evidence_lifecycle_drives_gap_status(client, make_tenant):
    t = make_tenant()
    ctl = t.first_control("AC-01")
    path = f"{API}/controls/{ctl['id']}"
    client.patch(path, json={"status": "implemented"}, headers=t.h("compliance_manager"))
    assert client.get(path, headers=t.h("owner")).json()["gap_status"] == "partial"

    up = _upload(
        client,
        t.h("contributor"),
        ctl["id"],
        collected_on=str(date.today() - timedelta(days=200)),
        valid_until=str(date.today() + timedelta(days=90)),
    )
    assert up.status_code == 201, up.text
    ev = up.json()
    assert ev["status"] == "pending_review"
    assert ev["sha256"] == hashlib.sha256(b"evidence bytes").hexdigest()
    assert ev["content_type"] == "text/plain"  # derived from the extension, not the client header

    dl = client.get(f"{API}/evidence/{ev['id']}/download", headers=t.h("auditor_readonly"))
    assert dl.content == b"evidence bytes" and "attachment" in dl.headers["content-disposition"]

    reject = client.post(
        f"{API}/evidence/{ev['id']}/review", json={"decision": "rejected"}, headers=t.h("compliance_manager")
    )
    assert reject.status_code == 422
    ok = client.post(
        f"{API}/evidence/{ev['id']}/review", json={"decision": "accepted"}, headers=t.h("compliance_manager")
    )
    assert ok.json()["is_current"] is True
    assert client.get(path, headers=t.h("owner")).json()["gap_status"] == "implemented"

    client.patch(
        f"{API}/evidence/{ev['id']}",
        headers=t.h("compliance_manager"),
        json={"valid_until": str(date.today() - timedelta(days=1)), "description": "expired"},
    )
    assert client.get(path, headers=t.h("owner")).json()["gap_status"] == "partial"
    expired = client.get(f"{API}/evidence", params={"expired": True}, headers=t.h("owner")).json()
    assert [e["id"] for e in expired] == [ev["id"]]


def test_evidence_guards(client, make_tenant):
    t = make_tenant()
    ctl = t.first_control("CR-01")
    h = t.h("compliance_manager")
    assert _upload(client, h, ctl["id"], name="run.exe").status_code == 415
    assert _upload(client, h, ctl["id"], content=b"x" * (1024 * 1024 + 1)).status_code == 413
    assert _upload(client, h, ctl["id"], name="../../etc/passwd.txt").json()["file_name"] == "passwd.txt"
    own = _upload(client, h, ctl["id"]).json()
    self_review = client.post(f"{API}/evidence/{own['id']}/review", json={"decision": "accepted"}, headers=h)
    assert self_review.status_code == 409
    link_only = client.post(
        f"{API}/evidence",
        headers=h,
        data={"title": "Wiki", "collected_on": str(date.today()), "source_url": "javascript:x"},
    )
    assert link_only.status_code == 422
    assert (
        client.post(
            f"{API}/evidence",
            headers=t.h("auditor_readonly"),
            data={"title": "x", "collected_on": str(date.today()), "source_url": "https://a.example"},
        ).status_code
        == 403
    )


def test_local_storage_rejects_escape(tmp_path):
    store = LocalStorage(str(tmp_path))
    store.put("t/1", b"ok", "text/plain")
    assert store.get("t/1") == b"ok"
    try:
        store.get("../outside")
    except ValueError:
        pass
    else:
        raise AssertionError("path traversal not blocked")


def test_s3_storage_uses_kms_encryption():
    calls = {}

    class Stub:
        def put_object(self, **kw):
            calls.update(kw)

        def get_object(self, **kw):
            return {"Body": io.BytesIO(b"data")}

        def delete_object(self, **kw):
            calls["deleted"] = kw["Key"]

    s3 = S3Storage("bucket", "evidence", client=Stub())
    s3.put("tenant/obj", b"data", "text/plain")
    assert calls["ServerSideEncryption"] == "aws:kms" and calls["Key"] == "evidence/tenant/obj"
    assert s3.get("tenant/obj") == b"data"
    s3.delete("tenant/obj")
    assert calls["deleted"] == "evidence/tenant/obj"
