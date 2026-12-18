import math
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import CompanyContext, require_company_member, require_role
from app.models.company import CompanyRole
from app.models.task import ActivityLog, Attachment, Task
from app.schemas.board import AttachmentResponse, PaginatedResponse
from app.security import utc_now
from app.services.realtime_manager import realtime_manager, record_board_event
from app.services.storage import resolve_attachment_path, save_attachment_file

router = APIRouter(
    prefix="/api/companies/{company_id}/projects/{project_id}/tasks/{task_id}/attachments",
    tags=["attachments"],
)


def _verify_task(db: Session, company_id: UUID, project_id: UUID, task_id: UUID) -> Task:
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


@router.get("", response_model=PaginatedResponse[AttachmentResponse])
def list_attachments(
    project_id: UUID,
    task_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> PaginatedResponse[AttachmentResponse]:
    company_id = ctx.membership.company_id
    _verify_task(db, company_id, project_id, task_id)

    total = int(
        db.scalar(
            select(func.count(Attachment.id)).where(
                Attachment.company_id == company_id,
                Attachment.task_id == task_id,
            )
        )
        or 0
    )
    rows = db.scalars(
        select(Attachment)
        .where(Attachment.company_id == company_id, Attachment.task_id == task_id)
        .order_by(Attachment.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return PaginatedResponse(
        items=[
            AttachmentResponse(
                id=a.id,
                task_id=a.task_id,
                uploader_id=a.uploader_id,
                original_filename=a.original_filename,
                content_type=a.content_type,
                size_bytes=a.size_bytes,
                created_at=a.created_at,
            )
            for a in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.post("", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    project_id: UUID,
    task_id: UUID,
    file: UploadFile = File(...),
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AttachmentResponse:
    company_id = ctx.membership.company_id
    _verify_task(db, company_id, project_id, task_id)

    storage_key, original_name, size_bytes = await save_attachment_file(
        file, company_id, settings.upload_dir, settings.max_attachment_bytes
    )
    content_type = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
    now = utc_now()

    attachment = Attachment(
        company_id=company_id,
        task_id=task_id,
        uploader_id=ctx.user.id,
        original_filename=original_name,
        storage_key=storage_key,
        content_type=content_type,
        size_bytes=size_bytes,
        created_at=now,
    )
    db.add(attachment)
    db.add(
        ActivityLog(
            company_id=company_id,
            project_id=project_id,
            task_id=task_id,
            actor_id=ctx.user.id,
            action="attachment.uploaded",
            changes={"filename": {"new": original_name}, "size_bytes": {"new": size_bytes}},
            created_at=now,
        )
    )
    event_dict = record_board_event(
        db,
        company_id,
        project_id,
        "attachment.uploaded",
        {"task_id": str(task_id), "filename": original_name},
    )
    db.commit()
    db.refresh(attachment)
    await realtime_manager.broadcast_project_event(company_id, project_id, event_dict)

    return AttachmentResponse(
        id=attachment.id,
        task_id=attachment.task_id,
        uploader_id=attachment.uploader_id,
        original_filename=attachment.original_filename,
        content_type=attachment.content_type,
        size_bytes=attachment.size_bytes,
        created_at=attachment.created_at,
    )


@router.get("/{attachment_id}/download")
def download_attachment(
    project_id: UUID,
    task_id: UUID,
    attachment_id: UUID,
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    company_id = ctx.membership.company_id
    _verify_task(db, company_id, project_id, task_id)

    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.company_id == company_id,
            Attachment.task_id == task_id,
        )
    )
    if attachment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")

    path = resolve_attachment_path(settings.upload_dir, attachment.storage_key)
    return FileResponse(
        path=path,
        media_type=attachment.content_type,
        filename=attachment.original_filename,
        headers={
            "Content-Disposition": f'attachment; filename="{attachment.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(
    project_id: UUID,
    task_id: UUID,
    attachment_id: UUID,
    ctx: CompanyContext = Depends(require_role(CompanyRole.OWNER, CompanyRole.MEMBER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    company_id = ctx.membership.company_id
    _verify_task(db, company_id, project_id, task_id)

    attachment = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.company_id == company_id,
            Attachment.task_id == task_id,
        )
    )
    if attachment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")

    try:
        path = resolve_attachment_path(settings.upload_dir, attachment.storage_key)
        path.unlink(missing_ok=True)
    except HTTPException:
        pass

    db.delete(attachment)
    db.commit()
