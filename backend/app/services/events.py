"""Tiny in-process event bus. The service layer publishes; the realtime layer subscribes.

This keeps business logic independent of WebSockets (and lets us swap in Redis pub/sub
for multi-process deployments without touching the services).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable

log = logging.getLogger(__name__)


@dataclass
class AuctionEvent:
    type: str  # RFQ_CREATED | BID_SUBMITTED | RANK_SHIFT | AUCTION_EXTENDED | AUCTION_CLOSED
    rfq_id: str
    message: str
    snapshot: dict  # full RFQDetail JSON so clients can simply re-render
    data: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"type": self.type, "rfq_id": self.rfq_id, "message": self.message, "data": self.data, "snapshot": self.snapshot}


Handler = Callable[[AuctionEvent], Awaitable[None]]


class EventBus:
    def __init__(self) -> None:
        self._handlers: list[Handler] = []

    def subscribe(self, handler: Handler) -> None:
        self._handlers.append(handler)

    async def publish(self, event: AuctionEvent) -> None:
        for h in self._handlers:
            try:
                await h(event)
            except Exception:  # a broken subscriber must never break bidding
                log.exception("event handler failed")
