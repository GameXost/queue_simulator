from fastapi import APIRouter, WebSocket
from starlette.concurrency import run_in_threadpool

from app.db import SessionLocal
from app.realtime import hub
from app.services import sessions

router = APIRouter(tags=["realtime"])


def _queue_exists(code: str) -> bool:
    with SessionLocal() as db:
        return sessions.get_by_code(db, code) is not None


@router.websocket("/ws/s/{code}", name="queue_ws")
async def queue_socket(ws: WebSocket, code: str) -> None:
    if not await run_in_threadpool(_queue_exists, code):
        await ws.close(code=1008)
        return

    await hub.connect(code, ws)
    try:
        while (await ws.receive())["type"] != "websocket.disconnect":
            pass
    finally:
        hub.disconnect(code, ws)
