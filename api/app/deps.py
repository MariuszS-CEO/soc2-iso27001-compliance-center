"""Request-scoped dependencies: authentication, authorization and tenant scoping."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import Base, get_db
from app.models import ApiToken, User
from app.security import Permission, digest_token, has_permission

bearer = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def as_utc(value: datetime) -> datetime:
    """SQLite drops tzinfo; treat naive values from the database as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Principal:
    user: User
    token_id: uuid.UUID
    ip_address: str | None

    @property
    def tenant_id(self) -> uuid.UUID:
        return self.user.tenant_id

    @property
    def role(self) -> str:
        return self.user.role

    def can(self, permission: Permission) -> bool:
        return has_permission(self.role, permission)


_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_principal(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _UNAUTHORIZED
    token = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest_token(credentials.credentials)))
    now = datetime.now(UTC)
    if token is None or token.revoked_at is not None or as_utc(token.expires_at) <= now:
        raise _UNAUTHORIZED
    user = db.get(User, token.user_id)
    if user is None or not user.is_active or user.tenant_id != token.tenant_id:
        raise _UNAUTHORIZED
    client = request.client.host if request.client else None
    return Principal(user=user, token_id=token.id, ip_address=client)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require(permission: Permission) -> Callable[..., Principal]:
    def checker(principal: CurrentPrincipal) -> Principal:
        if not principal.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Role '{principal.role}' lacks '{permission}'")
        return principal

    return checker


def get_scoped[M: Base](db: Session, model: type[M], obj_id: uuid.UUID, tenant_id: uuid.UUID) -> M:
    """Load a tenant-owned row or raise 404.

    Cross-tenant lookups return 404 rather than 403 so the API never confirms that an
    identifier exists in another tenant.
    """
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "tenant_id", None) != tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found")
    return obj


def validate_control_ids(db: Session, tenant_id: uuid.UUID, control_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Reject links to controls that do not exist in the caller's tenant."""
    from app.models import Control  # local import avoids a cycle at module import time

    wanted = list(dict.fromkeys(control_ids))
    if not wanted:
        return []
    found = set(db.scalars(select(Control.id).where(Control.tenant_id == tenant_id, Control.id.in_(wanted))))
    missing = [str(c) for c in wanted if c not in found]
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown control id(s): {', '.join(missing)}"
        )
    return wanted


def validate_user_id(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    user = db.get(User, user_id)
    if user is None or user.tenant_id != tenant_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown user id")
