"""Authentication endpoints for single-user access."""

from fastapi import APIRouter, Depends, Request, status
from pymongo.asynchronous.database import AsyncDatabase

from app.api.deps import get_current_user
from app.db.client import get_database
from app.models.auth import (
    AuthStatusResponse,
    LoginRequest,
    SetupAccountRequest,
    TokenResponse,
    UserPublic,
)
from app.services.auth_service import AuthService


router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/status", response_model=AuthStatusResponse)
async def auth_status(db: AsyncDatabase = Depends(get_database)) -> AuthStatusResponse:
    """Check whether initial single-user account setup is required."""
    service = AuthService(db)
    return AuthStatusResponse(setup_required=await service.is_setup_required())


@router.post("/setup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def setup_account(
    payload: SetupAccountRequest,
    db: AsyncDatabase = Depends(get_database),
) -> TokenResponse:
    """Create the single user account if no user exists yet."""
    service = AuthService(db)
    return await service.setup_initial_account(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
    )


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncDatabase = Depends(get_database),
) -> TokenResponse:
    """Authenticate single user and return JWT bearer token."""
    client_ip = request.client.host if request.client else "unknown"
    service = AuthService(db)
    return await service.authenticate(
        email=payload.email,
        password=payload.password,
        client_ip=client_ip,
    )


@router.get("/me", response_model=UserPublic)
async def get_me(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    """Return currently authenticated user profile."""
    return current_user
