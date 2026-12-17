import math
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import CompanyContext, require_company_member, require_role
from app.models.company import CompanyMembership, CompanyRole
from app.models.project import BoardColumn, Project
from app.models.task import ActivityLog, Comment, Task, TaskPriority
from app.models.user import User
from app.schemas.board import (
    ActivityResponse,
    CommentCreateRequest,
    CommentResponse,
    PaginatedResponse,
    TaskCreateRequest,
    TaskMoveRequest,
    TaskResponse,
    TaskUpdateRequest,
)
from app.security import utc_now
from app.services.realtime_manager import realtime_manager, record_board_event

router = APIRouter(
    prefix="/api/companies/{company_id}/projects/{project_id}/tasks",
    tags=["tasks"],
)


def _verify_project(db: Session, company_id: UUID, project_id: UUID) -> Project:
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.company_id == company_id)
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


def _verify_column(db: Session, company_id: UUID, project_id: UUID, column_id: UUID) -> BoardColumn:
    column = db.scalar(
        select(BoardColumn).where(
            BoardColumn.id == column_id,
            BoardColumn.company_id == company_id,
            BoardColumn.project_id == project_id,
        )
    )
    if column is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Column not found")
    return column


def _verify_assignee(db: Session, company_id: UUID, assignee_id: UUID | None) -> None:
    if assignee_id is None:
        return
    member = db.scalar(
        select(CompanyMembership).where(
            CompanyMembership.company_id == company_id,
            CompanyMembership.user_id == assignee_id,
        )
    )
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Assignee must belong to this company",
        )


def _get_task_or_404(db: Session, company_id: UUID, project_id: UUID, task_id: UUID) -> Task:
    task = db.scalar(
        select(Task).where(
            Task.id == task_id,
            Task.company_id == company_id,
            Task.project_id == project_id,
        )
    )
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task


def _to_task_response(task: Task, user_names: dict[UUID, str]) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        company_id=task.company_id,
        project_id=task.project_id,
        column_id=task.column_id,
        assignee_id=task.assignee_id,
        assignee_name=user_names.get(task.assignee_id) if task.assignee_id else None,
        title=task.title,
        description=task.description,
        priority=task.priority,
        due_date=task.due_date,
        position=task.position,
        version=task.version,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _load_user_names(db: Session, user_ids: set[UUID]) -> dict[UUID, str]:
    if not user_ids:
        return {}
    rows = db.execute(select(User.id, User.display_name).where(User.id.in_(user_ids))).all()
    return {r.id: r.display_name for r in rows}


def _rebalance_column(db: Session, company_id: UUID, project_id: UUID, column_id: UUID) -> None:
    stmt = (
        select(Task)
        .where(
            Task.company_id == company_id,
            Task.project_id == project_id,
            Task.column_id == column_id,
        )
        .order_by(Task.position.asc(), Task.id.asc())
    )
    if db.bind and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    tasks = db.scalars(stmt).all()
    for idx, t in enumerate(tasks, start=1):
        t.position = float(idx * 1000)
    db.flush()


@router.get("", response_model=PaginatedResponse[TaskResponse])
def list_tasks(
    project_id: UUID,
    q: str | None = Query(default=None, max_length=200),
    column_id: UUID | None = None,
    priority: TaskPriority | None = None,
    assignee_id: UUID | None = None,
    due_before: date | None = None,
    due_after: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> PaginatedResponse[TaskResponse]:
    company_id = ctx.membership.company_id
    _verify_project(db, company_id, project_id)

    filters = [Task.company_id == company_id, Task.project_id == project_id]
    if column_id is not None:
        filters.append(Task.column_id == column_id)
    if priority is not None:
        filters.append(Task.priority == priority)
    if assignee_id is not None:
        filters.append(Task.assignee_id == assignee_id)
    if due_before is not None:
        filters.append(Task.due_date <= due_before)
    if due_after is not None:
        filters.append(Task.due_date >= due_after)
    if q and q.strip():
        term = f"%{q.strip()}%"
        filters.append(or_(Task.title.ilike(term), Task.description.ilike(term)))

    total = int(db.scalar(select(func.count(Task.id)).where(*filters)) or 0)
    rows = db.scalars(
        select(Task)
        .where(*filters)
        .order_by(Task.position.asc(), Task.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    names = _load_user_names(db, {t.assignee_id for t in rows if t.assignee_id is not None})
    return PaginatedResponse(
        items=[_to_task_response(t, names) for t in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    project_id: UUID,
    body: TaskCreateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> TaskResponse:
    company_id = ctx.membership.company_id
    _verify_project(db, company_id, project_id)
    _verify_assignee(db, company_id, body.assignee_id)

    if body.column_id is not None:
        target_col = _verify_column(db, company_id, project_id, body.column_id)
    else:
        target_col = db.scalar(
            select(BoardColumn)
            .where(BoardColumn.company_id == company_id, BoardColumn.project_id == project_id)
            .order_by(BoardColumn.position.asc())
        )
        if target_col is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Project has no columns"
            )

    max_pos = db.scalar(
        select(func.max(Task.position)).where(
            Task.company_id == company_id,
            Task.project_id == project_id,
            Task.column_id == target_col.id,
        )
    )
    now = utc_now()
    task = Task(
        company_id=company_id,
        project_id=project_id,
        column_id=target_col.id,
        assignee_id=body.assignee_id,
        title=body.title.strip(),
        description=body.description,
        priority=body.priority,
        due_date=body.due_date,
        position=float(max_pos or 0.0) + 1000.0,
        version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    db.flush()

    db.add(
        ActivityLog(
            company_id=company_id,
            project_id=project_id,
            task_id=task.id,
            actor_id=ctx.user.id,
            action="task.created",
            changes={"title": {"new": task.title}, "column": {"new": target_col.name}},
            created_at=now,
        )
    )
    names = _load_user_names(db, {task.assignee_id} if task.assignee_id else set())
    task_payload = _to_task_response(task, names).model_dump(mode="json")
    event_dict = record_board_event(db, company_id, project_id, "task.created", {"task": task_payload})
    db.commit()
    db.refresh(task)
    realtime_manager.schedule_broadcast(company_id, project_id, event_dict)

    return _to_task_response(task, names)


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    project_id: UUID,
    task_id: UUID,
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> TaskResponse:
    task = _get_task_or_404(db, ctx.membership.company_id, project_id, task_id)
    names = _load_user_names(db, {task.assignee_id} if task.assignee_id else set())
    return _to_task_response(task, names)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    project_id: UUID,
    task_id: UUID,
    body: TaskUpdateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> TaskResponse:
    company_id = ctx.membership.company_id
    current = _get_task_or_404(db, company_id, project_id, task_id)

    if body.assignee_id is not None:
        _verify_assignee(db, company_id, body.assignee_id)

    updates: dict = {}
    changes: dict = {}

    if body.title is not None and body.title.strip() != current.title:
        updates["title"] = body.title.strip()
        changes["title"] = {"old": current.title, "new": updates["title"]}
    if body.description is not None and body.description != current.description:
        updates["description"] = body.description
        changes["description"] = {"old": current.description, "new": body.description}
    if body.priority is not None and body.priority != current.priority:
        updates["priority"] = body.priority
        changes["priority"] = {"old": current.priority.value, "new": body.priority.value}
    if body.clear_assignee and current.assignee_id is not None:
        updates["assignee_id"] = None
        changes["assignee_id"] = {"old": str(current.assignee_id), "new": None}
    elif body.assignee_id is not None and body.assignee_id != current.assignee_id:
        updates["assignee_id"] = body.assignee_id
        changes["assignee_id"] = {
            "old": str(current.assignee_id) if current.assignee_id else None,
            "new": str(body.assignee_id),
        }
    if body.clear_due_date and current.due_date is not None:
        updates["due_date"] = None
        changes["due_date"] = {"old": current.due_date.isoformat(), "new": None}
    elif body.due_date is not None and body.due_date != current.due_date:
        updates["due_date"] = body.due_date
        changes["due_date"] = {
            "old": current.due_date.isoformat() if current.due_date else None,
            "new": body.due_date.isoformat(),
        }

    now = utc_now()
    updates["version"] = body.version + 1
    updates["updated_at"] = now

    stmt = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.company_id == company_id,
            Task.project_id == project_id,
            Task.version == body.version,
        )
        .values(**updates)
    )
    result = db.execute(stmt)
    if result.rowcount == 0:
        db.rollback()
        latest = _get_task_or_404(db, company_id, project_id, task_id)
        names = _load_user_names(db, {latest.assignee_id} if latest.assignee_id else set())
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "This task was updated by another user. Review the latest version before saving.",
                "current_task": _to_task_response(latest, names).model_dump(mode="json"),
            },
        )

    if changes:
        db.add(
            ActivityLog(
                company_id=company_id,
                project_id=project_id,
                task_id=task_id,
                actor_id=ctx.user.id,
                action="task.updated",
                changes=changes,
                created_at=now,
            )
        )
    refreshed = _get_task_or_404(db, company_id, project_id, task_id)
    names = _load_user_names(db, {refreshed.assignee_id} if refreshed.assignee_id else set())
    task_resp = _to_task_response(refreshed, names)
    event_dict = record_board_event(
        db,
        company_id,
        project_id,
        "task.updated",
        {"task": task_resp.model_dump(mode="json")},
    )
    db.commit()
    realtime_manager.schedule_broadcast(company_id, project_id, event_dict)
    return task_resp


@router.post("/{task_id}/move", response_model=TaskResponse)
def move_task(
    project_id: UUID,
    task_id: UUID,
    body: TaskMoveRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> TaskResponse:
    company_id = ctx.membership.company_id
    current = _get_task_or_404(db, company_id, project_id, task_id)
    target_col = _verify_column(db, company_id, project_id, body.target_column_id)

    prev_pos: float | None = None
    next_pos: float | None = None

    if body.prev_task_id is not None:
        prev_task = _get_task_or_404(db, company_id, project_id, body.prev_task_id)
        if prev_task.column_id != target_col.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="prev_task_id is not in target column",
            )
        prev_pos = prev_task.position

    if body.next_task_id is not None:
        next_task = _get_task_or_404(db, company_id, project_id, body.next_task_id)
        if next_task.column_id != target_col.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="next_task_id is not in target column",
            )
        next_pos = next_task.position

    if prev_pos is not None and next_pos is not None:
        if abs(next_pos - prev_pos) < 1e-5:
            _rebalance_column(db, company_id, project_id, target_col.id)
            prev_pos = _get_task_or_404(db, company_id, project_id, body.prev_task_id).position  # type: ignore[arg-type]
            next_pos = _get_task_or_404(db, company_id, project_id, body.next_task_id).position  # type: ignore[arg-type]
        new_position = (prev_pos + next_pos) / 2.0
    elif prev_pos is not None:
        new_position = prev_pos + 1000.0
    elif next_pos is not None:
        new_position = next_pos - 1000.0
    else:
        max_pos = db.scalar(
            select(func.max(Task.position)).where(
                Task.company_id == company_id,
                Task.project_id == project_id,
                Task.column_id == target_col.id,
                Task.id != task_id,
            )
        )
        new_position = float(max_pos or 0.0) + 1000.0

    now = utc_now()
    old_column_id = current.column_id
    stmt = (
        update(Task)
        .where(
            Task.id == task_id,
            Task.company_id == company_id,
            Task.project_id == project_id,
            Task.version == body.version,
        )
        .values(
            column_id=target_col.id,
            position=new_position,
            version=body.version + 1,
            updated_at=now,
        )
    )
    result = db.execute(stmt)
    if result.rowcount == 0:
        db.rollback()
        latest = _get_task_or_404(db, company_id, project_id, task_id)
        names = _load_user_names(db, {latest.assignee_id} if latest.assignee_id else set())
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Task moved or edited concurrently by another user.",
                "current_task": _to_task_response(latest, names).model_dump(mode="json"),
            },
        )

    db.add(
        ActivityLog(
            company_id=company_id,
            project_id=project_id,
            task_id=task_id,
            actor_id=ctx.user.id,
            action="task.moved",
            changes={
                "column_id": {"old": str(old_column_id), "new": str(target_col.id)},
                "position": {"old": current.position, "new": new_position},
            },
            created_at=now,
        )
    )
    refreshed = _get_task_or_404(db, company_id, project_id, task_id)
    names = _load_user_names(db, {refreshed.assignee_id} if refreshed.assignee_id else set())
    task_resp = _to_task_response(refreshed, names)
    event_dict = record_board_event(
        db,
        company_id,
        project_id,
        "task.moved",
        {"task": task_resp.model_dump(mode="json"), "old_column_id": str(old_column_id)},
    )
    db.commit()
    realtime_manager.schedule_broadcast(company_id, project_id, event_dict)
    return task_resp


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    project_id: UUID,
    task_id: UUID,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> None:
    company_id = ctx.membership.company_id
    task = _get_task_or_404(db, company_id, project_id, task_id)
    old_col_id = str(task.column_id)
    db.delete(task)
    event_dict = record_board_event(
        db,
        company_id,
        project_id,
        "task.deleted",
        {"task_id": str(task_id), "column_id": old_col_id},
    )
    db.commit()
    realtime_manager.schedule_broadcast(company_id, project_id, event_dict)


@router.get("/{task_id}/comments", response_model=PaginatedResponse[CommentResponse])
def list_comments(
    project_id: UUID,
    task_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> PaginatedResponse[CommentResponse]:
    company_id = ctx.membership.company_id
    _get_task_or_404(db, company_id, project_id, task_id)

    total = int(
        db.scalar(
            select(func.count(Comment.id)).where(
                Comment.company_id == company_id, Comment.task_id == task_id
            )
        )
        or 0
    )
    rows = db.scalars(
        select(Comment)
        .where(Comment.company_id == company_id, Comment.task_id == task_id)
        .order_by(Comment.created_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    names = _load_user_names(db, {c.author_id for c in rows})
    return PaginatedResponse(
        items=[
            CommentResponse(
                id=c.id,
                task_id=c.task_id,
                author_id=c.author_id,
                author_name=names.get(c.author_id, "Teammate"),
                body=c.body,
                created_at=c.created_at,
            )
            for c in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("/{task_id}/comments", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
def create_comment(
    project_id: UUID,
    task_id: UUID,
    body: CommentCreateRequest,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
) -> CommentResponse:
    company_id = ctx.membership.company_id
    _get_task_or_404(db, company_id, project_id, task_id)

    now = utc_now()
    comment = Comment(
        company_id=company_id,
        task_id=task_id,
        author_id=ctx.user.id,
        body=body.body.strip(),
        created_at=now,
    )
    db.add(comment)
    db.add(
        ActivityLog(
            company_id=company_id,
            project_id=project_id,
            task_id=task_id,
            actor_id=ctx.user.id,
            action="comment.added",
            changes={"preview": {"new": comment.body[:100]}},
            created_at=now,
        )
    )
    event_dict = record_board_event(
        db,
        company_id,
        project_id,
        "comment.added",
        {"task_id": str(task_id), "comment_id": str(comment.id)},
    )
    db.commit()
    db.refresh(comment)
    realtime_manager.schedule_broadcast(company_id, project_id, event_dict)
    return CommentResponse(
        id=comment.id,
        task_id=comment.task_id,
        author_id=comment.author_id,
        author_name=ctx.user.display_name,
        body=comment.body,
        created_at=comment.created_at,
    )


@router.get("/{task_id}/activity", response_model=PaginatedResponse[ActivityResponse])
def list_activity(
    project_id: UUID,
    task_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ActivityResponse]:
    company_id = ctx.membership.company_id
    _get_task_or_404(db, company_id, project_id, task_id)

    total = int(
        db.scalar(
            select(func.count(ActivityLog.id)).where(
                ActivityLog.company_id == company_id, ActivityLog.task_id == task_id
            )
        )
        or 0
    )
    rows = db.scalars(
        select(ActivityLog)
        .where(ActivityLog.company_id == company_id, ActivityLog.task_id == task_id)
        .order_by(ActivityLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    names = _load_user_names(db, {a.actor_id for a in rows})
    return PaginatedResponse(
        items=[
            ActivityResponse(
                id=a.id,
                task_id=a.task_id,
                actor_id=a.actor_id,
                actor_name=names.get(a.actor_id, "Teammate"),
                action=a.action,
                changes=a.changes,
                created_at=a.created_at,
            )
            for a in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )
