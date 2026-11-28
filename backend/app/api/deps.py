"""
Request dependencies: optional JWT auth + RBAC guards.

When AUTH_ENABLED=false (default) every dependency returns None / passes,
so existing clients and tests keep working with zero tokens.
"""

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings
from app.db.roadmap_models import UserRole
from app.services.auth_service import decode_token, get_user_by_email, role_satisfies

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
):
    settings = get_settings()
    if not settings.AUTH_ENABLED:
        return None
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    payload = decode_token(creds.credentials)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token"
        )
    user = await get_user_by_email(payload["sub"])
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found"
        )
    return user


def require_role(required: UserRole):
    async def _guard(user=Depends(get_current_user)):
        settings = get_settings()
        if not settings.AUTH_ENABLED:
            return user  # open mode
        if user is None:
            raise HTTPException(status_code=401, detail="Unauthorized")
        if not role_satisfies(user.role.value if hasattr(user.role, "value") else str(user.role), required):
            raise HTTPException(status_code=403, detail="Forbidden: insufficient role")
        return user

    return _guard


def owner_scope(user) -> str | None:
    """Multi-tenant scope: email of the caller, or None in open mode."""
    if user is None:
        return None
    return getattr(user, "email", None)
