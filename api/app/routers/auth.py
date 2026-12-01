"""Login, logout and current-principal endpoints."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.config import get_settings
from app.deps import CurrentPrincipal, DbSession, as_utc
from app.models import ApiToken, Tenant, User
from app.schemas import LoginRequest, MeOut, TenantOut, TokenResponse, UserOut
from app.security import ROLE_PERMISSIONS, burn_password_check, new_token, verify_password
from app.services import audit

router = APIRouter(prefix="/auth", tags=["auth"])
_INVALID = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid tenant, email or password")


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, request: Request, db: DbSession) -> TokenResponse:
    settings = get_settings()
    now = datetime.now(UTC)
    tenant = db.scalar(select(Tenant).where(Tenant.slug == body.tenant.lower()))
    user = (
        db.scalar(select(User).where(User.tenant_id == tenant.id, User.email == body.email.lower()))
        if tenant
        else None
    )
    if user is None or not user.is_active:
        burn_password_check(body.password)  # equalize timing to avoid account enumeration
        raise _INVALID
    if user.locked_until and as_utc(user.locked_until) > now:
        burn_password_check(body.password)
        raise _INVALID
    ip = request.client.host if request.client else None
    if not verify_password(body.password, user.password_hash):
        user.failed_logins += 1
        if user.failed_logins >= settings.login_max_failures:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_logins = 0
            audit.record(
                db,
                tenant_id=user.tenant_id,
                actor_id=user.id,
                action="auth.locked",
                entity_type="user",
                entity_id=user.id,
                ip_address=ip,
            )
        db.commit()
        raise _INVALID

    token, digest = new_token()
    expires = now + timedelta(hours=settings.token_ttl_hours)
    db.add(ApiToken(tenant_id=user.tenant_id, user_id=user.id, token_hash=digest, expires_at=expires))
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now
    audit.record(
        db,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        ip_address=ip,
    )
    db.commit()
    return TokenResponse(access_token=token, expires_at=expires)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(principal: CurrentPrincipal, db: DbSession) -> None:
    token = db.get(ApiToken, principal.token_id)
    if token is not None:
        token.revoked_at = datetime.now(UTC)
    audit.record(
        db,
        tenant_id=principal.tenant_id,
        actor_id=principal.user.id,
        action="auth.logout",
        entity_type="user",
        entity_id=principal.user.id,
        ip_address=principal.ip_address,
    )
    db.commit()


@router.get("/me", response_model=MeOut)
def me(principal: CurrentPrincipal, db: DbSession) -> MeOut:
    tenant = db.get(Tenant, principal.tenant_id)
    return MeOut(
        user=UserOut.model_validate(principal.user),
        tenant=TenantOut.model_validate(tenant),
        permissions=sorted(p.value for p in ROLE_PERMISSIONS[principal.role]),
    )
