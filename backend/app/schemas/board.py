from datetime import date, datetime
from typing import Generic, TypeVar
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.task import TaskPriority

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class ColumnCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ColumnResponse(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    position: float


class ProjectCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)


class ProjectResponse(BaseModel):
    id: UUID
    company_id: UUID
    name: str
    description: str
    created_at: datetime
    columns: list[ColumnResponse] = []
    latest_event_seq: int = 0


class TaskCreateRequest(BaseModel):
    column_id: UUID | None = None
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=10000)
    assignee_id: UUID | None = None
    priority: TaskPriority = TaskPriority.MEDIUM
    due_date: date | None = None


class TaskUpdateRequest(BaseModel):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=10000)
    assignee_id: UUID | None = None
    clear_assignee: bool = False
    priority: TaskPriority | None = None
    due_date: date | None = None
    clear_due_date: bool = False


class TaskMoveRequest(BaseModel):
    version: int = Field(ge=1)
    target_column_id: UUID
    prev_task_id: UUID | None = None
    next_task_id: UUID | None = None


class TaskResponse(BaseModel):
    id: UUID
    company_id: UUID
    project_id: UUID
    column_id: UUID
    assignee_id: UUID | None
    assignee_name: str | None = None
    title: str
    description: str
    priority: TaskPriority
    due_date: date | None
    position: float
    version: int
    created_at: datetime
    updated_at: datetime


class CommentCreateRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class CommentResponse(BaseModel):
    id: UUID
    task_id: UUID
    author_id: UUID
    author_name: str
    body: str
    created_at: datetime


class AttachmentResponse(BaseModel):
    id: UUID
    task_id: UUID
    uploader_id: UUID
    original_filename: str
    content_type: str
    size_bytes: int
    created_at: datetime


class ActivityResponse(BaseModel):
    id: UUID
    task_id: UUID
    actor_id: UUID
    actor_name: str
    action: str
    changes: dict
    created_at: datetime
