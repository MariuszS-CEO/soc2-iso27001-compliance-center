"""Authentication primitives and the role-based access control (RBAC) matrix.

Demo-grade authentication: bcrypt password hashes plus opaque, revocable bearer tokens.
It is deliberately not SSO; see docs/security.md for the production identity roadmap.
"""

import hashlib
import secrets
from enum import StrEnum

import bcrypt

from app.config import get_settings

TOKEN_PREFIX = "cc_"  # noqa: S105 - a public prefix that makes leaked tokens easy to detect by scanners


class Permission(StrEnum):
    READ = "read"
    MANAGE_CONTROLS = "controls:manage"
    UPDATE_OWNED_CONTROLS = "controls:update_owned"
    SUBMIT_EVIDENCE = "evidence:submit"
    REVIEW_EVIDENCE = "evidence:review"
    MANAGE_POLICIES = "policies:manage"
    APPROVE_POLICIES = "policies:approve"
    MANAGE_RISKS = "risks:manage"
    MANAGE_VENDORS = "vendors:manage"
    EXPORT_REPORTS = "reports:export"
    VIEW_AUDIT_LOG = "audit_log:view"
    MANAGE_USERS = "users:manage"


_MANAGER = {
    Permission.READ,
    Permission.MANAGE_CONTROLS,
    Permission.UPDATE_OWNED_CONTROLS,
    Permission.SUBMIT_EVIDENCE,
    Permission.REVIEW_EVIDENCE,
    Permission.MANAGE_POLICIES,
    Permission.APPROVE_POLICIES,
    Permission.MANAGE_RISKS,
    Permission.MANAGE_VENDORS,
    Permission.EXPORT_REPORTS,
    Permission.VIEW_AUDIT_LOG,
}

ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "owner": frozenset(Permission),
    "admin": frozenset(Permission),
    "compliance_manager": frozenset(_MANAGER),
    "contributor": frozenset({Permission.READ, Permission.UPDATE_OWNED_CONTROLS, Permission.SUBMIT_EVIDENCE}),
    "auditor_readonly": frozenset({Permission.READ, Permission.EXPORT_REPORTS, Permission.VIEW_AUDIT_LOG}),
}


def has_permission(role: str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(
        password.encode("utf-8"), bcrypt.gensalt(rounds=get_settings().bcrypt_rounds)
    ).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


# A valid hash used to equalize timing when the account does not exist.
_DUMMY_HASH: dict[int, str] = {}


def burn_password_check(password: str) -> None:
    """Spend the same bcrypt work as a real check so unknown accounts are not distinguishable by timing."""
    rounds = get_settings().bcrypt_rounds
    if rounds not in _DUMMY_HASH:
        _DUMMY_HASH[rounds] = bcrypt.hashpw(b"timing-equalizer", bcrypt.gensalt(rounds=rounds)).decode(
            "ascii"
        )
    verify_password(password, _DUMMY_HASH[rounds])


def new_token() -> tuple[str, str]:
    """Return ``(token, sha256_hex)``. Only the digest is persisted."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return token, digest_token(token)


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validate_password_strength(password: str) -> None:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters long")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        raise ValueError("Password must mix at least three of: lowercase, uppercase, digits, symbols")
