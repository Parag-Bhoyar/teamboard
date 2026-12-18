from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import CompanyContext, get_current_user, require_company_member, require_role
from app.models.company import Company, CompanyMembership, CompanyRole
from app.models.user import User
from app.schemas.company import (
    CompanyCreateRequest,
    CompanyResponse,
    MemberResponse,
    MemberRoleUpdateRequest,
)
from app.services.realtime_manager import realtime_manager

router = APIRouter(prefix="/api/companies", tags=["companies"])


@router.get("", response_model=list[CompanyResponse])
def list_my_companies(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CompanyResponse]:
    rows = db.execute(
        select(Company, CompanyMembership.role)
        .join(CompanyMembership, CompanyMembership.company_id == Company.id)
        .where(CompanyMembership.user_id == user.id)
        .order_by(Company.created_at.desc())
    ).all()
    return [
        CompanyResponse(id=c.id, name=c.name, role=role, created_at=c.created_at)
        for c, role in rows
    ]


@router.post("", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
def create_company(
    body: CompanyCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CompanyResponse:
    company = Company(name=body.name.strip())
    db.add(company)
    db.flush()

    membership = CompanyMembership(
        company_id=company.id,
        user_id=user.id,
        role=CompanyRole.OWNER,
    )
    db.add(membership)
    db.commit()
    db.refresh(company)

    return CompanyResponse(
        id=company.id,
        name=company.name,
        role=CompanyRole.OWNER,
        created_at=company.created_at,
    )


@router.get("/{company_id}", response_model=CompanyResponse)
def get_company(
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> CompanyResponse:
    company = db.get(Company, ctx.membership.company_id)
    if company is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")
    return CompanyResponse(
        id=company.id,
        name=company.name,
        role=ctx.membership.role,
        created_at=company.created_at,
    )


@router.get("/{company_id}/members", response_model=list[MemberResponse])
def list_company_members(
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> list[MemberResponse]:
    rows = db.execute(
        select(User, CompanyMembership)
        .join(CompanyMembership, CompanyMembership.user_id == User.id)
        .where(CompanyMembership.company_id == ctx.membership.company_id)
        .order_by(CompanyMembership.created_at.asc())
    ).all()
    return [
        MemberResponse(
            user_id=u.id,
            email=u.email,
            display_name=u.display_name,
            role=m.role,
            created_at=m.created_at,
        )
        for u, m in rows
    ]


@router.patch("/{company_id}/members/{member_user_id}", response_model=MemberResponse)
async def update_member_role(
    member_user_id: UUID,
    body: MemberRoleUpdateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER)),
    db: Session = Depends(get_db),
) -> MemberResponse:
    membership = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == ctx.membership.company_id,
            CompanyMembership.user_id == member_user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    if membership.role == CompanyRole.OWNER and body.role != CompanyRole.OWNER:
        owner_count = db.scalar(
            select(func.count(CompanyMembership.user_id)).where(
                CompanyMembership.company_id == ctx.membership.company_id,
                CompanyMembership.role == CompanyRole.OWNER,
            )
        )
        if int(owner_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote the last owner of the company",
            )

    membership.role = body.role
    db.commit()
    db.refresh(membership)
    await realtime_manager.broadcast_company_event(
        ctx.membership.company_id,
        {
            "event_type": "member.role_updated",
            "payload": {"user_id": str(member_user_id), "role": membership.role.value},
        },
    )
    member_user = db.get(User, member_user_id)
    assert member_user is not None
    return MemberResponse(
        user_id=member_user.id,
        email=member_user.email,
        display_name=member_user.display_name,
        role=membership.role,
        created_at=membership.created_at,
    )


@router.delete("/{company_id}/members/{member_user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_company_member(
    member_user_id: UUID,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER)),
    db: Session = Depends(get_db),
) -> None:
    membership = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == ctx.membership.company_id,
            CompanyMembership.user_id == member_user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")

    if membership.role == CompanyRole.OWNER:
        owner_count = db.scalar(
            select(func.count(CompanyMembership.user_id)).where(
                CompanyMembership.company_id == ctx.membership.company_id,
                CompanyMembership.role == CompanyRole.OWNER,
            )
        )
        if int(owner_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last owner of the company",
            )

    db.delete(membership)
    db.commit()
    await realtime_manager.disconnect_user_from_company(member_user_id, ctx.membership.company_id)
