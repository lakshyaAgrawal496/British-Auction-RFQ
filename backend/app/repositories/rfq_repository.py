from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..models import RFQ, AuctionStatus

_FULL = (selectinload(RFQ.config), selectinload(RFQ.quotes), selectinload(RFQ.activity_logs))


class RFQRepository:
    """All database access for the RFQ aggregate (RFQ + config + quotes + logs)."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get(self, rfq_id: str) -> RFQ | None:
        res = await self.session.execute(select(RFQ).options(*_FULL).where(RFQ.id == rfq_id))
        return res.scalar_one_or_none()

    async def list_all(self, status: AuctionStatus | None = None) -> list[RFQ]:
        stmt = select(RFQ).options(*_FULL).order_by(RFQ.created_at.desc())
        if status:
            stmt = stmt.where(RFQ.status == status)
        res = await self.session.execute(stmt)
        return list(res.scalars().all())

    async def due_for_closing(self, now: datetime) -> list[str]:
        res = await self.session.execute(
            select(RFQ.id).where(RFQ.status == AuctionStatus.ACTIVE, RFQ.bid_close_time <= now)
        )
        return list(res.scalars().all())

    def add(self, *objs) -> None:
        self.session.add_all(objs)
