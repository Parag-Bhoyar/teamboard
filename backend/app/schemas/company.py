from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.company import CompanyRole


class CompanyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)


class CompanyResponse(BaseModel):
    id: UUID
    name: str
    role: CompanyRole
    created_at: datetime


class MemberResponse(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    role: CompanyRole
    created_at: datetime


class MemberRoleUpdateRequest(BaseModel):
    role: CompanyRole


class InviteCreateRequest(BaseModel):
    role: Literal["member", "viewer"] = "member"
    expires_in_hours: int | None = Field(default=None, ge=1, le=168)


class InviteResponse(BaseModel):
    id: UUID
    company_id: UUID
    role: CompanyRole
    expires_at: datetime
    used_at: datetime | None
    created_at: datetime
    invite_url: str | None = None
    token: str | None = None


class InvitePreviewResponse(BaseModel):
    company_id: UUID
    company_name: str
    role: CompanyRole
    expires_at: datetime
    valid: bool
    reason: str | None = None
