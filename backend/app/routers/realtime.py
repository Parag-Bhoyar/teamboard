from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import CompanyContext, require_company_member
from app.models.company import CompanyMembership
from app.models.events import BoardEvent
from app.models.project import Project
from app.models.user import UserSession
from app.security import ensure_utc, hash_token, utc_now
from app.services.realtime_manager import realtime_manager

router = APIRouter(prefix="/api/companies/{company_id}/projects/{project_id}", tags=["realtime"])


@router.get("/events")
def get_missed_events(
    project_id: UUID,
    since_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: CompanyContext = Depends(require_company_member),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Fetch persisted board events after since_seq for reconnect catch-up."""
    company_id = ctx.membership.company_id
    project = db.scalar(
        select(Project).where(Project.id == project_id, Project.company_id == company_id)
    )
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    events = db.scalars(
        select(BoardEvent)
        .where(
            BoardEvent.company_id == company_id,
            BoardEvent.project_id == project_id,
            BoardEvent.seq > since_seq,
        )
        .order_by(BoardEvent.seq.asc())
        .limit(limit)
    ).all()

    return [
        {
            "seq": ev.seq,
            "company_id": str(ev.company_id),
            "project_id": str(ev.project_id),
            "event_type": ev.event_type,
            "payload": ev.payload,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in events
    ]


@router.websocket("/ws")
async def project_websocket(
    websocket: WebSocket,
    company_id: UUID,
    project_id: UUID,
    since_seq: int | None = Query(default=None, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    raw_token = websocket.cookies.get(settings.session_cookie_name)
    if not raw_token:
        db.close()
        await websocket.close(code=4401, reason="Authentication required")
        return

    try:
        session = db.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(raw_token))
        )
        if session is None or ensure_utc(session.expires_at) <= utc_now():
            await websocket.close(code=4401, reason="Invalid or expired session")
            return

        membership = db.scalar(
            select(CompanyMembership).where(
                CompanyMembership.company_id == company_id,
                CompanyMembership.user_id == session.user_id,
            )
        )
        if membership is None:
            await websocket.close(code=4403, reason="Forbidden")
            return

        project = db.scalar(
            select(Project).where(Project.id == project_id, Project.company_id == company_id)
        )
        if project is None:
            await websocket.close(code=4404, reason="Project not found")
            return

        user_id = session.user_id
        backlog: list[dict] = []
        if since_seq is not None:
            events = db.scalars(
                select(BoardEvent)
                .where(
                    BoardEvent.company_id == company_id,
                    BoardEvent.project_id == project_id,
                    BoardEvent.seq > since_seq,
                )
                .order_by(BoardEvent.seq.asc())
                .limit(200)
            ).all()
            backlog = [
                {
                    "seq": ev.seq,
                    "company_id": str(ev.company_id),
                    "project_id": str(ev.project_id),
                    "event_type": ev.event_type,
                    "payload": ev.payload,
                    "created_at": ev.created_at.isoformat(),
                }
                for ev in events
            ]
    finally:
        db.close()

    await realtime_manager.connect(websocket, user_id, company_id, project_id)
    try:
        for ev in backlog:
            await websocket.send_json(ev)
        while True:
            # Keep connection alive and handle client pings
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        realtime_manager.disconnect(websocket, user_id, company_id, project_id)
