from dataclasses import dataclass
from typing import Callable
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models.company import CompanyMembership, CompanyRole
from app.models.user import User, UserSession
from app.security import ensure_utc, hash_token, utc_now


@dataclass
class CompanyContext:
    user: User
    membership: CompanyMembership


def get_current_session(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UserSession:
    """Authenticate the caller from the HTTP-only session cookie."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    token_hash = hash_token(raw_token)
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
    if session is None or ensure_utc(session.expires_at) <= utc_now():
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    return session


def get_current_user(
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> User:
    """Return the authenticated User for the active session."""
    user = db.get(User, session.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


def require_company_member(
    company_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyContext:
    """Ensure the authenticated user belongs to the requested company."""
    membership = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company_id,
            CompanyMembership.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this company",
        )
    return CompanyContext(user=user, membership=membership)


def require_role(*allowed_roles: CompanyRole) -> Callable[..., CompanyContext]:
    """Dependency factory enforcing specific company roles."""

    def _dependency(ctx: CompanyContext = Depends(require_company_member)) -> CompanyContext:
        if ctx.membership.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action",
            )
        return ctx

    return _dependency
