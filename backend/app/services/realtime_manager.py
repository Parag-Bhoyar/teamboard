import asyncio
import logging
from collections import defaultdict
from typing import Any
from uuid import UUID

from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.models.events import BoardEvent
from app.security import utc_now

logger = logging.getLogger("teamboard.realtime")


class RealtimeManager:
    """Manages active project WebSocket rooms and instant membership revocation."""

    def __init__(self) -> None:
        self._rooms: dict[tuple[UUID, UUID], set[tuple[UUID, WebSocket]]] = defaultdict(set)
        self._user_sockets: dict[tuple[UUID, UUID], set[WebSocket]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(
        self, websocket: WebSocket, user_id: UUID, company_id: UUID, project_id: UUID
    ) -> None:
        await websocket.accept()
        self._loop = asyncio.get_running_loop()
        self._rooms[(company_id, project_id)].add((user_id, websocket))
        self._user_sockets[(company_id, user_id)].add(websocket)

    def disconnect(
        self, websocket: WebSocket, user_id: UUID, company_id: UUID, project_id: UUID
    ) -> None:
        self._rooms[(company_id, project_id)].discard((user_id, websocket))
        if not self._rooms[(company_id, project_id)]:
            self._rooms.pop((company_id, project_id), None)
        self._user_sockets[(company_id, user_id)].discard(websocket)
        if not self._user_sockets[(company_id, user_id)]:
            self._user_sockets.pop((company_id, user_id), None)

    async def broadcast_project_event(
        self, company_id: UUID, project_id: UUID, event: dict[str, Any]
    ) -> None:
        subscribers = list(self._rooms.get((company_id, project_id), ()))
        for user_id, ws in subscribers:
            try:
                await ws.send_json(event)
            except Exception:
                self.disconnect(ws, user_id, company_id, project_id)

    async def broadcast_company_event(self, company_id: UUID, event: dict[str, Any]) -> None:
        """Broadcast a company-wide event (e.g. role change) to all connected project sockets."""
        for (cid, pid), subscribers in list(self._rooms.items()):
            if cid != company_id:
                continue
            for user_id, ws in list(subscribers):
                try:
                    await ws.send_json(event)
                except Exception:
                    self.disconnect(ws, user_id, cid, pid)

    def schedule_broadcast(
        self, company_id: UUID, project_id: UUID, event: dict[str, Any]
    ) -> None:
        """Schedule a broadcast safely from either an async or sync route thread."""
        try:
            running_loop = asyncio.get_running_loop()
            running_loop.create_task(self.broadcast_project_event(company_id, project_id, event))
            return
        except RuntimeError:
            pass

        if self._loop is not None and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(
                self.broadcast_project_event(company_id, project_id, event), self._loop
            )

    async def disconnect_user_from_company(self, user_id: UUID, company_id: UUID) -> int:
        """Immediately sever every live WebSocket for a removed company member."""
        sockets = list(self._user_sockets.get((company_id, user_id), ()))
        closed = 0
        for ws in sockets:
            try:
                await ws.close(code=4003, reason="Membership revoked")
            except Exception:
                pass
            closed += 1

        # Purge from all rooms belonging to this company
        for key in [k for k in self._rooms if k[0] == company_id]:
            self._rooms[key] = {(uid, ws) for (uid, ws) in self._rooms[key] if uid != user_id}
            if not self._rooms[key]:
                self._rooms.pop(key, None)
        self._user_sockets.pop((company_id, user_id), None)
        return closed


realtime_manager = RealtimeManager()


def record_board_event(
    db: Session,
    company_id: UUID,
    project_id: UUID,
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Append a persistent BoardEvent inside the caller's transaction and return its JSON dict."""
    event = BoardEvent(
        company_id=company_id,
        project_id=project_id,
        event_type=event_type,
        payload=payload,
        created_at=utc_now(),
    )
    db.add(event)
    db.flush()
    return {
        "seq": event.seq,
        "company_id": str(event.company_id),
        "project_id": str(event.project_id),
        "event_type": event.event_type,
        "payload": event.payload,
        "created_at": event.created_at.isoformat(),
    }
