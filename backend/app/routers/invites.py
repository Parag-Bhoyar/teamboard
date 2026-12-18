from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import CompanyContext, get_current_user, require_role
from app.models.company import Company, CompanyMembership, CompanyRole, Invite
from app.models.user import User
from app.schemas.company import (
    CompanyResponse,
    InviteCreateRequest,
    InvitePreviewResponse,
    InviteResponse,
)
from app.security import ensure_utc, generate_token, hash_token, utc_now

router = APIRouter(tags=["invites"])


@router.post(
    "/api/companies/{company_id}/invites",
    response_model=InviteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_invite(
    body: InviteCreateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InviteResponse:
    raw_token = generate_token()
    ttl_hours = body.expires_in_hours or settings.invite_ttl_hours
    invite = Invite(
        company_id=ctx.membership.company_id,
        token_hash=hash_token(raw_token),
        role=CompanyRole(body.role),
        created_by=ctx.user.id,
        expires_at=utc_now() + timedelta(hours=ttl_hours),
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)

    invite_url = f"{settings.app_base_url.rstrip('/')}/invite/{raw_token}"
    return InviteResponse(
        id=invite.id,
        company_id=invite.company_id,
        role=invite.role,
        expires_at=invite.expires_at,
        used_at=invite.used_at,
        created_at=invite.created_at,
        invite_url=invite_url,
        token=raw_token,
    )


@router.get("/api/companies/{company_id}/invites", response_model=list[InviteResponse])
def list_invites(
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER)),
    db: Session = Depends(get_db),
) -> list[InviteResponse]:
    invites = db.scalars(
        select(Invite)
        .where(Invite.company_id == ctx.membership.company_id)
        .order_by(Invite.created_at.desc())
    ).all()
    return [
        InviteResponse(
            id=inv.id,
            company_id=inv.company_id,
            role=inv.role,
            expires_at=inv.expires_at,
            used_at=inv.used_at,
            created_at=inv.created_at,
        )
        for inv in invites
    ]


@router.get("/api/invites/{token}", response_model=InvitePreviewResponse)
def preview_invite(token: str, db: Session = Depends(get_db)) -> InvitePreviewResponse:
    invite = db.scalar(select(Invite).where(Invite.token_hash == hash_token(token)))
    if invite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite link not found")

    company = db.get(Company, invite.company_id)
    assert company is not None

    now = utc_now()
    reason: str | None = None
    valid = True
    if invite.used_at is not None:
        valid = False
        reason = "This invite link has already been used."
    elif ensure_utc(invite.expires_at) <= now:
        valid = False
        reason = "This invite link has expired."

    return InvitePreviewResponse(
        company_id=company.id,
        company_name=company.name,
        role=invite.role,
        expires_at=invite.expires_at,
        valid=valid,
        reason=reason,
    )


@router.post("/api/invites/{token}/accept", response_model=CompanyResponse)
def accept_invite(
    token: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyResponse:
    now = utc_now()
    token_digest = hash_token(token)

    # Atomic single-use claim prevents race conditions where two requests redeem the same invite.
    stmt = (
        update(Invite)
        .where(
            Invite.token_hash == token_digest,
            Invite.used_at.is_(None),
            Invite.expires_at > now,
        )
        .values(used_at=now, used_by=user.id)
        .returning(Invite.company_id, Invite.role)
    )
    claimed = db.execute(stmt).first()
    if claimed is None:
        existing_invite = db.scalar(select(Invite).where(Invite.token_hash == token_digest))
        if existing_invite is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite link not found")
        if existing_invite.used_at is not None:
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="This invite link has already been used",
            )
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This invite link has expired",
        )

    company_id, invited_role = claimed.company_id, claimed.role
    membership = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company_id,
            CompanyMembership.user_id == user.id,
        )
    )
    if membership is None:
        membership = CompanyMembership(
            company_id=company_id,
            user_id=user.id,
            role=invited_role,
        )
        db.add(membership)

    db.commit()
    company = db.get(Company, company_id)
    assert company is not None
    return CompanyResponse(
        id=company.id,
        name=company.name,
        role=membership.role,
        created_at=company.created_at,
    )
