from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.user import AuthAttempt
from app.security import utc_now


def _count_recent_failures(db: Session, attempt_key: str, window_start) -> int:
    """Count failed sign-in attempts for a key after the most recent success in the window."""
    last_success = db.scalar(
        select(func.max(AuthAttempt.created_at)).where(
            AuthAttempt.attempt_key == attempt_key,
            AuthAttempt.succeeded.is_(True),
            AuthAttempt.created_at >= window_start,
        )
    )
    cutoff = max(window_start, last_success) if last_success is not None else window_start
    count = db.scalar(
        select(func.count(AuthAttempt.id)).where(
            AuthAttempt.attempt_key == attempt_key,
            AuthAttempt.succeeded.is_(False),
            AuthAttempt.created_at > cutoff if last_success is not None else AuthAttempt.created_at >= cutoff,
        )
    )
    return int(count or 0)


def check_login_rate_limit(db: Session, client_ip: str, email: str, settings: Settings) -> None:
    """Block sign-in attempts when failures exceed the configured threshold."""
    window_start = utc_now() - timedelta(seconds=settings.login_rate_limit_window_seconds)
    keys = [f"ip:{client_ip}", f"email:{email.strip().lower()}"]
    for key in keys:
        if _count_recent_failures(db, key, window_start) >= settings.login_rate_limit_max_attempts:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many failed sign-in attempts. Please wait and try again.",
            )


def record_login_attempt(db: Session, client_ip: str, email: str, succeeded: bool) -> None:
    """Persist a sign-in attempt for both IP and email keys."""
    now = utc_now()
    db.add_all(
        [
            AuthAttempt(attempt_key=f"ip:{client_ip}", succeeded=succeeded, created_at=now),
            AuthAttempt(attempt_key=f"email:{email.strip().lower()}", succeeded=succeeded, created_at=now),
        ]
    )
    db.commit()
