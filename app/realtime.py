"""Подписки WebSocket по коду сдачи. Хранятся в памяти одного процесса."""

import logging
from contextlib import suppress

from anyio import create_task_group, fail_after, from_thread, move_on_after
from fastapi import WebSocket, WebSocketDisconnect

logger = logging.getLogger(__name__)

SEND_TIMEOUT = 2


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = {}

    async def connect(self, code: str, ws: WebSocket) -> None:
        await ws.accept()
        self.rooms.setdefault(code, set()).add(ws)

    def disconnect(self, code: str, ws: WebSocket) -> None:
        room = self.rooms.get(code)
        if room is None:
            return
        room.discard(ws)
        if not room:
            self.rooms.pop(code, None)

    async def _send_changed(self, code: str, ws: WebSocket) -> None:
        try:
            with fail_after(SEND_TIMEOUT):
                await ws.send_text("changed")
        except (OSError, RuntimeError, WebSocketDisconnect):
            self.disconnect(code, ws)
            with move_on_after(SEND_TIMEOUT), suppress(OSError, RuntimeError, WebSocketDisconnect):
                await ws.close(code=1011)

    async def notify_changed(self, code: str) -> None:
        subscribers = tuple(self.rooms.get(code, ()))
        if subscribers:
            async with create_task_group() as tasks:
                for ws in subscribers:
                    tasks.start_soon(self._send_changed, code, ws)

    def notify_from_thread(self, code: str) -> None:
        if not self.rooms.get(code):
            return
        try:
            from_thread.run(self.notify_changed, code)
        except Exception:
            logger.exception(
                "Не удалось обновить очередь %s у подписчиков", code)


hub = Hub()
