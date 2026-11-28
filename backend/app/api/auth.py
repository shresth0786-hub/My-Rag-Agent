"""JWT auth endpoints (Roadmap). Open registration; first user becomes admin."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.db.roadmap_models import UserRole
from app.services.auth_service import authenticate, create_access_token, create_user, get_user_by_email
from app.api.deps import get_current_user

router = APIRouter(prefix="/auth", tags=["Auth"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    email: str
    role: str


@router.post("/register", response_model=TokenResponse, status_code=201)
async def register(body: RegisterRequest):
    # Bootstrap: very first registered user becomes admin.
    existing_admin_check = await get_user_by_email(body.email)
    if existing_admin_check:
        raise HTTPException(status_code=409, detail="Email already registered")
    # naive "first user is admin": try admin, fall back to user on conflict is
    # handled inside create_user; here we check if any admin exists.
    from sqlalchemy import select
    from app.db.postgres import get_db_session
    from app.db.roadmap_models import User

    async with get_db_session() as session:
        any_user = await session.scalar(select(User).limit(1))
        role = UserRole.ADMIN if any_user is None else UserRole.USER
    try:
        user = await create_user(body.email, body.password, role)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    token = create_access_token(user.email, user.role.value if hasattr(user.role, "value") else str(user.role))
    return TokenResponse(access_token=token, email=user.email, role=str(user.role.value if hasattr(user.role, "value") else user.role))


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest):
    user = await authenticate(body.email, body.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
        )
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    return TokenResponse(
        access_token=create_access_token(user.email, role),
        email=user.email,
        role=role,
    )


@router.get("/me")
async def me(user=Depends(get_current_user)):
    if user is None:
        return {"auth_enabled": False, "user": None}
    role = user.role.value if hasattr(user.role, "value") else str(user.role)
    return {"auth_enabled": True, "email": user.email, "role": role}
