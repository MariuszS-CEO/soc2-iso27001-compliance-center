"""Gap-analysis rules, the sample tenant's dashboard and executive exports."""

import io
from collections import Counter

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from openpyxl import load_workbook

from app.db import Base, get_engine
from app.services.gap import control_gap_status, readiness, rollup

API = "/api/v1"


def test_control_gap_rules():
    assert control_gap_status("implemented", 1) == "implemented"
    assert control_gap_status("implemented", 0) == "partial"
    assert control_gap_status("in_progress", 0) == "partial"
    assert control_gap_status("not_started", 2) == "partial"
    assert control_gap_status("not_started", 0) == "missing"
    assert control_gap_status("not_applicable", 0) == "not_applicable"


def test_requirement_rollup_and_readiness():
    assert rollup([]) == "missing"
    assert rollup(["not_applicable"]) == "not_applicable"
    assert rollup(["implemented", "not_applicable"]) == "implemented"
    assert rollup(["implemented", "missing"]) == "partial"
    assert rollup(["missing", "missing"]) == "missing"
    assert readiness(Counter(implemented=2, partial=2, missing=0, not_applicable=5)) == 75.0
    assert readiness(Counter(not_applicable=3)) == 100.0


def test_sample_tenant_dashboard(client, sample_headers):
    d = client.get(f"{API}/dashboard", headers=sample_headers["auditor_readonly"]).json()
    assert d["tenant"] == "Brightpath Cloud (sample)"
    assert d["controls"]["total"] == 34
    assert d["controls"]["by_gap"] == {"implemented": 18, "partial": 11, "missing": 4, "not_applicable": 1}
    assert d["evidence"] == {
        "total": 25,
        "accepted_current": 20,
        "pending_review": 3,
        "rejected": 1,
        "expired": 1,
        "expiring_30d": 1,
    }
    assert d["risks"]["open"] == 10
    assert sum(map(sum, d["risks"]["heatmap"])) == 10
    assert d["vendors"] == {
        "active": 8,
        "by_criticality": d["vendors"]["by_criticality"],
        "review_overdue": 2,
        "personal_data_without_dpa": 2,
    }
    assert d["policies"]["review_overdue"] == 1
    assert {f["code"] for f in d["frameworks"]} == {"SOC2", "ISO27001", "NIST_CSF", "GDPR"}
    assert "not an audit opinion" in d["disclaimer"]


def test_gap_endpoint_filters(client, sample_headers):
    g = client.get(
        f"{API}/gaps", params={"framework": "gdpr", "only_gaps": True}, headers=sample_headers["owner"]
    ).json()
    assert [f["code"] for f in g["frameworks"]] == ["GDPR"]
    assert all(r["status"] in ("partial", "missing") for r in g["frameworks"][0]["requirements"])
    assert all(c["gap_status"] in ("partial", "missing") for c in g["controls"]["items"])


def test_excel_report(client, sample_headers):
    res = client.get(f"{API}/reports/executive.xlsx", headers=sample_headers["compliance_manager"])
    assert res.status_code == 200
    wb = load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["Summary", "Requirement Gaps", "Control Gaps", "Risk Register", "Vendors"]
    assert wb.properties.creator == "Compliance Center"
    assert wb["Requirement Gaps"].max_row == 1 + 38 + 93 + 22 + 21
    assert wb["Control Gaps"].max_row == 35


def test_html_report_is_escaped_and_locked_down(client, make_tenant):
    h = make_tenant().h("compliance_manager")
    client.post(
        f"{API}/risks",
        headers=h,
        json={"ref": "R-XSS", "title": "<script>alert(1)</script>", "likelihood": 5, "impact": 5},
    )
    res = client.get(f"{API}/reports/executive.html", headers=h)
    assert "<script>alert(1)</script>" not in res.text
    assert "&lt;script&gt;" in res.text
    assert "default-src 'none'" in res.headers["content-security-policy"]


def test_security_headers_and_health(client):
    res = client.get("/healthz")
    assert res.json()["status"] == "ok"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert client.get("/readyz").status_code == 200
    spec = client.get("/openapi.json").json()
    assert "/api/v1/gaps" in spec["paths"]


def test_migration_matches_models():
    with get_engine().connect() as conn:
        assert compare_metadata(MigrationContext.configure(conn), Base.metadata) == []
