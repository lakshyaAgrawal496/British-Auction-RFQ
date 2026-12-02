import asyncio
import logging

from ..core.database import SessionLocal
from ..services import AuctionService

log = logging.getLogger(__name__)


async def auction_monitor(service: AuctionService, interval: float) -> None:
    """Background loop: closes auctions whose (possibly extended) close time has passed."""
    while True:
        try:
            await service.close_due_auctions(SessionLocal)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("auction monitor iteration failed")
        await asyncio.sleep(interval)
