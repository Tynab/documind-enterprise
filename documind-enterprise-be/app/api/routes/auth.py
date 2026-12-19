from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import settings
from app.dependencies import CurrentUser, DatabaseDependency
from app.models import User
from app.rate_limit import SlidingWindowLimiter, client_ip, enforce
from app.schemas import LoginRequest, TokenResponse, UserPublic
from app.security import burn_password_check, create_access_token, verify_password

router = APIRouter(prefix="/auth", tags=["Authentication"])

# One bucket per (IP, email) against password guessing on one account, and a
# wider per-IP bucket against one password tried across many emails.
login_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)
login_ip_limiter = SlidingWindowLimiter(settings.login_ip_rate_limit_per_minute)


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest, request: Request, database: DatabaseDependency
) -> TokenResponse:
    email = payload.email.lower()
    ip = client_ip(request)
    enforce(login_ip_limiter, ip)
    enforce(login_limiter, f"{ip}|{email}")

    user = database.scalar(
        select(User).options(joinedload(User.department)).where(User.email == email)
    )
    if user is None:
        burn_password_check(payload.password)
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email hoặc mật khẩu không chính xác.",
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Tài khoản đã bị vô hiệu hóa.")

    return TokenResponse(
        access_token=create_access_token(str(user.id), user.token_version),
        user=UserPublic.model_validate(user),
    )


@router.get("/me", response_model=UserPublic)
def me(current_user: CurrentUser) -> User:
    return current_user


@router.post("/logout", status_code=204)
def logout(current_user: CurrentUser, database: DatabaseDependency) -> None:
    """Sign out everywhere: every token issued so far stops working."""
    current_user.token_version += 1
    database.commit()
