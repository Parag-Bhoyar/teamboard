from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import CompanyContext, require_role
from app.models.company import CompanyRole
from app.models.project import Project
from app.models.task import TaskPriority
from app.services.ai_extractor import extract_tasks_from_notes

router = APIRouter(
    prefix="/api/companies/{company_id}/projects/{project_id}/ai",
    tags=["ai"],
)


class MeetingNotesRequest(BaseModel):
    notes: str = Field(min_length=5, max_length=15000)


class SuggestedTask(BaseModel):
    title: str
    description: str
    priority: TaskPriority
    due_date: date | None = None


class MeetingNotesResponse(BaseModel):
    source: str
    suggestions: list[SuggestedTask]


@router.post("/meeting-notes", response_model=MeetingNotesResponse)
async def suggest_tasks_from_meeting_notes(
    project_id: UUID,
    body: MeetingNotesRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MeetingNotesResponse:
    """Parse pasted meeting notes into suggested tasks without saving them."""
    project = db.scalar(
        select(Project).where(
            Project.id == project_id, Project.company_id == ctx.membership.company_id
        )
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    source, raw_items = await extract_tasks_from_notes(body.notes, settings)
    suggestions = [SuggestedTask(**item) for item in raw_items]
    return MeetingNotesResponse(source=source, suggestions=suggestions)
