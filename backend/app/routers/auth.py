import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import get_current_session, get_current_user
from app.models.company import Company, CompanyMembership
from app.models.user import PasswordResetToken, User, UserSession
from app.schemas.auth import (
    PasswordResetConfirmBody,
    PasswordResetRequestBody,
    SignInRequest,
    SignUpRequest,
    UserCompanySummary,
    UserResponse,
)
from app.security import (
    clear_session_cookie,
    generate_token,
    hash_password,
    hash_token,
    set_session_cookie,
    utc_now,
    verify_password,
)
from app.services.rate_limit import check_login_rate_limit, record_login_attempt

logger = logging.getLogger("teamboard.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])


def _build_user_response(db: Session, user: User) -> UserResponse:
    rows = db.execute(
        select(Company.id, Company.name, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(CompanyMembership.user_id == user.id)
        .order_by(Company.name.asc())
    ).all()
    companies = [UserCompanySummary(id=r.id, name=r.name, role=r.role) for r in rows]
    return UserResponse(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        created_at=user.created_at,
        companies=companies,
    )


def _create_session(db: Session, user: User, response: Response, settings: Settings) -> None:
    raw_token = generate_token()
    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=utc_now() + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.commit()
    set_session_cookie(response, raw_token, settings)


@router.post("/signup", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def signup(
    body: SignUpRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserResponse:
    normalized_email = body.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=normalized_email,
        password_hash=hash_password(body.password),
        display_name=body.display_name.strip(),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    _create_session(db, user, response, settings)
    return _build_user_response(db, user)


@router.post("/signin", response_model=UserResponse)
def signin(
    body: SignInRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserResponse:
    client_ip = request.client.host if request.client else "unknown"
    normalized_email = body.email.strip().lower()

    check_login_rate_limit(db, client_ip, normalized_email, settings)

    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(body.password, user.password_hash):
        record_login_attempt(db, client_ip, normalized_email, succeeded=False)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    record_login_attempt(db, client_ip, normalized_email, succeeded=True)
    _create_session(db, user, response, settings)
    return _build_user_response(db, user)


@router.post("/signout", status_code=status.HTTP_204_NO_CONTENT)
def signout(
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    db.execute(delete(UserSession).where(UserSession.id == session.id))
    db.commit()
    clear_session_cookie(response, settings)


@router.get("/me", response_model=UserResponse)
def me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    return _build_user_response(db, user)


@router.post("/password-reset/request")
def request_password_reset(
    body: PasswordResetRequestBody,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    normalized_email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is not None:
        raw_token = generate_token()
        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(raw_token),
            expires_at=utc_now() + timedelta(minutes=settings.password_reset_ttl_minutes),
        )
        db.add(reset_token)
        db.commit()

        reset_url = f"{settings.app_base_url.rstrip('/')}/reset-password?token={raw_token}"
        logger.info("Password reset link for %s: %s", normalized_email, reset_url)
        print(f"[TeamBoard Password Reset] {normalized_email} -> {reset_url}", flush=True)

    return {"message": "If an account exists for that email, a password reset link has been logged."}


@router.post("/password-reset/confirm")
def confirm_password_reset(
    body: PasswordResetConfirmBody,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    now = utc_now()
    token_digest = hash_token(body.token)

    stmt = (
        update(PasswordResetToken)
        .where(
            PasswordResetToken.token_hash == token_digest,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(PasswordResetToken.user_id)
    )
    user_id = db.scalar(stmt)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        )

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.password_hash = hash_password(body.new_password)
    # Revoke active sessions after a password reset so compromised sessions cannot persist.
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()

    return {"message": "Password updated successfully. Please sign in."}
