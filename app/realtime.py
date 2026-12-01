"""Подписки WebSocket по коду сдачи. Хранятся в памяти процесса — для MVP хватает одного воркера."""
from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = {}

    async def connect(self, code: str, ws: WebSocket) -> None:
        raise NotImplementedError

    def disconnect(self, code: str, ws: WebSocket) -> None:
        raise NotImplementedError

    async def notify_changed(self, code: str) -> None:
        raise NotImplementedError


hub = Hub()
