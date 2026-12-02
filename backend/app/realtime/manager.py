"""WebSocket connection hub. Rooms: one per RFQ plus a global "*" room for the listing page."""

from __future__ import annotations

import logging
from collections import defaultdict

from fastapi import WebSocket

from ..services.events import AuctionEvent

log = logging.getLogger(__name__)
ALL = "*"


class ConnectionManager:
    def __init__(self) -> None:
        self._rooms: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, room: str, ws: WebSocket) -> None:
        await ws.accept()
        self._rooms[room].add(ws)

    def disconnect(self, room: str, ws: WebSocket) -> None:
        self._rooms[room].discard(ws)

    def count(self, room: str) -> int:
        return len(self._rooms[room])

    async def _send(self, room: str, payload: dict) -> None:
        dead = []
        for ws in list(self._rooms[room]):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._rooms[room].discard(ws)

    async def handle_event(self, event: AuctionEvent) -> None:
        """EventBus subscriber: fan out to the RFQ room and the global room."""
        payload = event.to_json()
        await self._send(event.rfq_id, payload)
        await self._send(ALL, payload)
