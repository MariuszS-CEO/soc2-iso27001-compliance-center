"""Authentication and role-based access control."""

from conftest import PASSWORD

from app.security import ROLE_PERMISSIONS, Permission, has_permission, validate_password_strength

API = "/api/v1"


def test_login_me_logout(client, make_tenant):
    t = make_tenant()
    headers = t.h("compliance_manager")
    me = client.get(f"{API}/auth/me", headers=headers).json()
    assert me["user"]["role"] == "compliance_manager"
    assert me["tenant"]["slug"] == t.slug
    assert "users:manage" not in me["permissions"]
    assert client.post(f"{API}/auth/logout", headers=headers).status_code == 204
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401


def test_login_failures_are_generic_and_lock_out(client, make_tenant):
    t = make_tenant()
    bad = {"tenant": t.slug, "email": t.email("admin"), "password": "wrong-password"}
    unknown = {"tenant": t.slug, "email": "nobody@nowhere.example", "password": "x"}
    r1, r2 = client.post(f"{API}/auth/login", json=bad), client.post(f"{API}/auth/login", json=unknown)
    assert r1.status_code == r2.status_code == 401
    assert r1.json() == r2.json()
    for _ in range(4):
        client.post(f"{API}/auth/login", json=bad)
    locked = client.post(f"{API}/auth/login", json={**bad, "password": PASSWORD})
    assert locked.status_code == 401, "correct password must be refused while the account is locked"


def test_missing_or_garbage_token(client):
    assert client.get(f"{API}/controls").status_code == 401
    assert client.get(f"{API}/controls", headers={"Authorization": "Bearer cc_nope"}).status_code == 401


def test_role_matrix_is_least_privilege():
    assert ROLE_PERMISSIONS["owner"] == frozenset(Permission)
    assert not has_permission("auditor_readonly", Permission.MANAGE_CONTROLS)
    assert has_permission("auditor_readonly", Permission.EXPORT_REPORTS)
    assert not has_permission("contributor", Permission.REVIEW_EVIDENCE)
    assert not has_permission("compliance_manager", Permission.MANAGE_USERS)
    assert not has_permission("unknown-role", Permission.READ)


def test_api_enforces_roles(client, make_tenant):
    t = make_tenant()
    risk = {"ref": "R-1", "title": "Test risk", "likelihood": 3, "impact": 3}
    assert client.post(f"{API}/risks", json=risk, headers=t.h("auditor_readonly")).status_code == 403
    assert client.post(f"{API}/risks", json=risk, headers=t.h("contributor")).status_code == 403
    assert client.post(f"{API}/risks", json=risk, headers=t.h("compliance_manager")).status_code == 201
    assert client.get(f"{API}/reports/executive.html", headers=t.h("auditor_readonly")).status_code == 200
    assert client.get(f"{API}/reports/executive.html", headers=t.h("contributor")).status_code == 403
    assert client.get(f"{API}/audit-events", headers=t.h("contributor")).status_code == 403
    vendor = {"name": "Acme (test)"}
    assert client.post(f"{API}/vendors", json=vendor, headers=t.h("auditor_readonly")).status_code == 403


def test_contributor_can_only_update_owned_controls(client, make_tenant):
    t = make_tenant()
    control = t.first_control("AC-01")
    path = f"{API}/controls/{control['id']}"
    assert client.patch(path, json={"status": "in_progress"}, headers=t.h("contributor")).status_code == 403
    client.patch(path, json={"owner_id": str(t.users["contributor"])}, headers=t.h("admin"))
    ok = client.patch(
        path,
        json={"status": "in_progress", "implementation_notes": "Quarterly reviews in Q1"},
        headers=t.h("contributor"),
    )
    assert ok.status_code == 200 and ok.json()["status"] == "in_progress"
    assert client.patch(path, json={"title": "Renamed"}, headers=t.h("contributor")).status_code == 403


def test_user_admin_guards(client, make_tenant):
    t = make_tenant()
    new = {"email": "new@x.example", "full_name": "New", "role": "owner", "password": "Another-Passw0rd!"}
    assert client.post(f"{API}/users", json=new, headers=t.h("admin")).status_code == 403
    assert (
        client.post(f"{API}/users", json={**new, "password": "short"}, headers=t.h("owner")).status_code
        == 422
    )
    created = client.post(f"{API}/users", json={**new, "role": "contributor"}, headers=t.h("admin"))
    assert created.status_code == 201
    dup = client.post(f"{API}/users", json={**new, "role": "contributor"}, headers=t.h("admin"))
    assert dup.status_code == 409
    owner_id = t.users["owner"]
    assert (
        client.patch(f"{API}/users/{owner_id}", json={"role": "admin"}, headers=t.h("owner")).status_code
        == 400
    )
    assert (
        client.patch(f"{API}/users/{owner_id}", json={"is_active": False}, headers=t.h("admin")).status_code
        == 403
    )


def test_password_policy():
    for weak in ("short1!", "alllowercaseletters"):
        try:
            validate_password_strength(weak)
        except ValueError:
            continue
        raise AssertionError(f"{weak} should be rejected")
    validate_password_strength("Correct-Horse-9")
