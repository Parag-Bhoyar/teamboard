import math
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.deps import CompanyContext, require_company_member, require_role
from app.models.company import CompanyRole
from app.models.events import BoardEvent
from app.models.project import BoardColumn, Project
from app.schemas.board import (
    ColumnCreateRequest,
    ColumnResponse,
    PaginatedResponse,
    ProjectCreateRequest,
    ProjectResponse,
)
from app.services.realtime_manager import realtime_manager, record_board_event

router = APIRouter(prefix="/api/companies/{company_id}/projects", tags=["projects"])

DEFAULT_COLUMNS = ["To Do", "In Progress", "Done"]


def _to_project_response(project: Project, latest_event_seq: int = 0) -> ProjectResponse:
    cols = sorted(project.columns, key=lambda c: c.position)
    return ProjectResponse(
        id=project.id,
        company_id=project.company_id,
        name=project.name,
        description=project.description,
        created_at=project.created_at,
        columns=[
            ColumnResponse(id=c.id, project_id=c.project_id, name=c.name, position=c.position)
            for c in cols
        ],
        latest_event_seq=latest_event_seq,
    )


@router.get("", response_model=PaginatedResponse[ProjectResponse])
def list_projects(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ProjectResponse]:
    company_id = ctx.membership.company_id
    total = int(
        db.scalar(select(func.count(Project.id)).where(Project.company_id == company_id)) or 0
    )
    rows = db.scalars(
        select(Project)
        .options(selectinload(Project.columns))
        .where(Project.company_id == company_id)
        .order_by(Project.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return PaginatedResponse(
        items=[_to_project_response(p) for p in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    company_id = ctx.membership.company_id
    project = Project(
        company_id=company_id,
        name=body.name.strip(),
        description=body.description.strip(),
    )
    db.add(project)
    db.flush()

    for idx, col_name in enumerate(DEFAULT_COLUMNS, start=1):
        db.add(
            BoardColumn(
                company_id=company_id,
                project_id=project.id,
                name=col_name,
                position=float(idx * 1000),
            )
        )

    db.commit()
    loaded = db.scalar(
        select(Project)
        .options(selectinload(Project.columns))
        .where(Project.id == project.id, Project.company_id == company_id)
    )
    assert loaded is not None
    return _to_project_response(loaded)


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    company_id = ctx.membership.company_id
    project = db.scalar(
        select(Project)
        .options(selectinload(Project.columns))
        .where(Project.id == project_id, Project.company_id == company_id)
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    latest_seq = int(
        db.scalar(
            select(func.max(BoardEvent.seq)).where(
                BoardEvent.company_id == company_id,
                BoardEvent.project_id == project_id,
            )
        )
        or 0
    )
    return _to_project_response(project, latest_event_seq=latest_seq)


@router.post(
    "/{project_id}/columns",
    response_model=ColumnResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_column(
    project_id: UUID,
    body: ColumnCreateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> ColumnResponse:
    company_id = ctx.membership.company_id
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.company_id == company_id)
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    max_pos = db.scalar(
        select(func.max(BoardColumn.position)).where(
            BoardColumn.company_id == company_id,
            BoardColumn.project_id == project_id,
        )
    )
    col = BoardColumn(
        company_id=company_id,
        project_id=project_id,
        name=body.name.strip(),
        position=float(max_pos or 0.0) + 1000.0,
    )
    db.add(col)
    db.flush()
    col_resp = ColumnResponse(
        id=col.id, project_id=col.project_id, name=col.name, position=col.position
    )
    event_dict = record_board_event(
        db,
        company_id,
        project_id,
        "column.created",
        {"column": col_resp.model_dump(mode="json")},
    )
    db.commit()
    realtime_manager.schedule_broadcast(company_id, project_id, event_dict)
    return col_resp
