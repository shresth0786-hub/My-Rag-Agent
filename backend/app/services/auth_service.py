"""
JWT auth service (Roadmap): register / login / token verify + RBAC roles.

Password hashing uses passlib bcrypt. Tokens use python-jose HS256.
"""

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
from jose import JWTError, jwt
from sqlalchemy import select

from app.config import get_settings
from app.db.postgres import get_db_session
from app.db.roadmap_models import User, UserRole

ROLE_RANK = {UserRole.VIEWER: 0, UserRole.USER: 1, UserRole.ADMIN: 2}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except Exception:
        return False


def create_access_token(subject: str, role: str) -> str:
    settings = get_settings()
    expire = datetime.now(tz=timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": subject, "role": role, "exp": expire},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_token(token: str) -> dict | None:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None


async def get_user_by_email(email: str) -> User | None:
    async with get_db_session() as session:
        return await session.scalar(select(User).where(User.email == email.lower()))


async def create_user(email: str, password: str, role: UserRole = UserRole.USER) -> User:
    async with get_db_session() as session:
        existing = await session.scalar(select(User).where(User.email == email.lower()))
        if existing:
            raise ValueError("Email already registered")
        user = User(
            id=uuid.uuid4(),
            email=email.lower(),
            password_hash=hash_password(password),
            role=role,
        )
        session.add(user)
        await session.flush()
        await session.refresh(user)
        # detach values before commit closes session
        return user


async def authenticate(email: str, password: str) -> User | None:
    user = await get_user_by_email(email)
    if not user or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def role_satisfies(user_role: str, required: UserRole) -> bool:
    try:
        return ROLE_RANK[UserRole(user_role)] >= ROLE_RANK[required]
    except Exception:
        return False
