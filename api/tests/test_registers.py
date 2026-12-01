"""Policies, risks and vendors."""

API = "/api/v1"


def test_policy_lifecycle_with_segregation_of_duties(client, make_tenant):
    t = make_tenant()
    mgr, owner = t.h("compliance_manager"), t.h("owner")
    ctl = t.first_control("GOV-01")
    p = client.post(
        f"{API}/policies",
        headers=mgr,
        json={"code": "ISP-1", "title": "Security Policy", "body": "v1 text", "control_ids": [ctl["id"]]},
    )
    assert p.status_code == 201 and p.json()["status"] == "draft"
    pid = p.json()["id"]
    assert client.post(f"{API}/policies/{pid}/approve", headers=owner).status_code == 409  # not in review yet
    assert client.post(f"{API}/policies/{pid}/submit", headers=mgr).json()["status"] == "in_review"
    assert (
        client.post(f"{API}/policies/{pid}/approve", headers=mgr).status_code == 409
    )  # editor cannot approve
    approved = client.post(f"{API}/policies/{pid}/approve", headers=owner).json()
    assert approved["status"] == "approved" and approved["next_review_date"]

    edited = client.patch(f"{API}/policies/{pid}", json={"body": "v2 text"}, headers=mgr).json()
    assert edited["status"] == "draft" and edited["version"] == 2
    versions = client.get(f"{API}/policies/{pid}/versions", headers=t.h("auditor_readonly")).json()
    assert [(v["version"], v["body"]) for v in versions] == [(1, "v1 text")]
    assert (
        client.post(f"{API}/policies", json={"code": "ISP-1", "title": "dup"}, headers=mgr).status_code == 409
    )


def test_risk_scoring_and_acceptance(client, make_tenant):
    t = make_tenant()
    h = t.h("compliance_manager")
    r = client.post(
        f"{API}/risks",
        headers=h,
        json={
            "ref": "R-9",
            "title": "Outage",
            "likelihood": 4,
            "impact": 5,
            "residual_likelihood": 2,
            "residual_impact": 3,
        },
    ).json()
    assert (r["inherent_score"], r["residual_score"], r["severity"]) == (20, 6, "critical")
    assert (
        client.post(
            f"{API}/risks", headers=h, json={"ref": "R-8", "title": "x", "likelihood": 6, "impact": 1}
        ).status_code
        == 422
    )
    bad = client.patch(
        f"{API}/risks/{r['id']}", json={"status": "accepted", "treatment": "accept"}, headers=h
    )
    assert bad.status_code == 422
    ok = client.patch(
        f"{API}/risks/{r['id']}",
        headers=h,
        json={"status": "accepted", "treatment": "accept", "treatment_plan": "Board accepted"},
    )
    assert ok.status_code == 200
    ordered = client.get(f"{API}/risks", headers=h).json()
    assert ordered[0]["ref"] == "R-9"


def test_vendor_flags(client, make_tenant):
    t = make_tenant()
    h = t.h("compliance_manager")
    v = client.post(
        f"{API}/vendors",
        headers=h,
        json={
            "name": "Mailer (test)",
            "processes_personal_data": True,
            "criticality": "high",
            "next_review_date": "2020-01-01",
            "website": "https://mailer.example",
        },
    ).json()
    assert v["dpa_missing"] is True and v["review_overdue"] is True
    v = client.patch(f"{API}/vendors/{v['id']}", json={"dpa_signed": True}, headers=h).json()
    assert v["dpa_missing"] is False
    assert client.patch(f"{API}/vendors/{v['id']}", json={"unknown": 1}, headers=h).status_code == 422
    dash = client.get(f"{API}/dashboard", headers=h).json()
    assert dash["vendors"]["review_overdue"] == 1 and dash["vendors"]["personal_data_without_dpa"] == 0
