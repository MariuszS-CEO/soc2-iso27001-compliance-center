"""Shared fixtures.

Tests run against SQLite by default. Set ``CC_TEST_DATABASE_URL`` to an empty PostgreSQL database
to run the identical suite on PostgreSQL. The schema is always built with Alembic, so every run
also exercises the migration.
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="cc-tests-"))
os.environ["CC_DATABASE_URL"] = os.environ.get("CC_TEST_DATABASE_URL", f"sqlite:///{_TMP / 'test.db'}")
os.environ["CC_STORAGE_DIR"] = str(_TMP / "evidence")
os.environ["CC_ENVIRONMENT"] = "test"
os.environ["CC_BCRYPT_ROUNDS"] = "4"
os.environ["CC_MAX_UPLOAD_MB"] = "1"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.cli import DEFAULT_SAMPLE_DIR, _migrate  # noqa: E402
from app.db import get_sessionmaker  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.seed import create_tenant, install_control_library, load_sample, sync_frameworks  # noqa: E402
from app.services.storage import get_storage  # noqa: E402

PASSWORD = "Test-Passw0rd!"
ROLES = ("owner", "admin", "compliance_manager", "contributor", "auditor_readonly")


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    if "CC_TEST_DATABASE_URL" in os.environ:  # a throwaway database: start from a clean slate
        from sqlalchemy import text

        from app.db import Base, get_engine

        Base.metadata.drop_all(get_engine())
        with get_engine().begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    _migrate()
    with get_sessionmaker()() as db:
        sync_frameworks(db)
        load_sample(db, DEFAULT_SAMPLE_DIR, get_storage(), PASSWORD)
        db.commit()
    yield


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def db() -> Iterator[Session]:
    with get_sessionmaker()() as session:
        yield session


def login(client: TestClient, tenant: str, email: str, password: str = PASSWORD) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"tenant": tenant, "email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


class TenantCtx:
    def __init__(
        self, slug: str, tenant_id: uuid.UUID, users: dict[str, uuid.UUID], client: TestClient
    ) -> None:
        self.slug, self.id, self.users, self.client = slug, tenant_id, users, client
        self._headers: dict[str, dict[str, str]] = {}

    def email(self, role: str) -> str:
        return f"{role}@{self.slug}.example"

    def h(self, role: str) -> dict[str, str]:
        if role not in self._headers:
            self._headers[role] = login(self.client, self.slug, self.email(role))
        return self._headers[role]

    def first_control(self, code: str = "AC-01") -> dict:
        items = self.client.get("/api/v1/controls", params={"q": code}, headers=self.h("owner")).json()
        return next(i for i in items if i["code"] == code)


@pytest.fixture
def make_tenant(client: TestClient):  # type: ignore[no-untyped-def]
    """Factory: a fresh tenant with the starter library and one user per role."""

    def factory(prefix: str = "t") -> TenantCtx:
        from app.models import User
        from app.security import hash_password

        slug = f"{prefix}-{uuid.uuid4().hex[:8]}"
        with get_sessionmaker()() as db:
            tenant, owner = create_tenant(
                db,
                name=f"Test {slug}",
                slug=slug,
                owner_email=f"owner@{slug}.example",
                owner_name="Owner",
                owner_password=PASSWORD,
            )
            install_control_library(db, tenant.id)
            users = {"owner": owner.id}
            for role in ROLES[1:]:
                u = User(
                    tenant_id=tenant.id,
                    email=f"{role}@{slug}.example",
                    full_name=role.title(),
                    password_hash=hash_password(PASSWORD),
                    role=role,
                )
                db.add(u)
                db.flush()
                users[role] = u.id
            db.commit()
            return TenantCtx(slug, tenant.id, users, client)

    return factory


@pytest.fixture(scope="session")
def sample_headers(client: TestClient) -> dict[str, dict[str, str]]:
    users = {
        "owner": "olivia.reyes",
        "admin": "sam.okafor",
        "compliance_manager": "marcus.chen",
        "contributor": "priya.natarajan",
        "auditor_readonly": "avery.brooks",
    }
    out = {}
    for role, local in users.items():
        domain = "auditfirm.example" if role == "auditor_readonly" else "brightpath.example"
        out[role] = login(client, "brightpath", f"{local}@{domain}")
    return out
