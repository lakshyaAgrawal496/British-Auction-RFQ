"""Application service: orchestrates validation, ranking, extension, persistence and events."""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from ..core.clock import utcnow
from ..core.exceptions import AuctionNotOpenError, BidRuleError, NotFoundError, ValidationRuleError
from ..models import RFQ, ActivityLog, AuctionStatus, EventType, Quote, RFQConfig
from ..repositories import RFQRepository
from ..schemas import QuoteCreate, RFQCreate
from .auction_engine import Bid, ExtensionDecision, closing_status_for, decide_extension, rank_bids
from .events import AuctionEvent, EventBus
from .presenter import bids_of, build_detail, quote_out


@dataclass
class SubmitResult:
    rfq: RFQ
    quote: Quote
    decision: ExtensionDecision
    message: str


def _money(v) -> str:
    return f"${v:,.2f}"


class AuctionService:
    def __init__(self, bus: EventBus, clock: Callable[[], datetime] = utcnow):
        self.bus = bus
        self.clock = clock
        # One lock per RFQ so two bids can never race on the same close time.
        # (Single-process only. For multi-worker deployments use SELECT ... FOR UPDATE on PostgreSQL.)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    # ---------------------------------------------------------------- create
    async def create_rfq(self, session: AsyncSession, data: RFQCreate) -> RFQ:
        now = self.clock()
        if data.bid_close_time <= now:
            raise ValidationRuleError("bid_close_time must be in the future")

        rfq_id = f"RFQ-{uuid.uuid4().hex[:8].upper()}"
        rfq = RFQ(
            id=rfq_id,
            rfq_name=data.rfq_name.strip(),
            origin=data.origin.strip(),
            destination=data.destination.strip(),
            pickup_date=data.pickup_date,
            bid_start_time=data.bid_start_time,
            bid_close_time=data.bid_close_time,
            original_bid_close_time=data.bid_close_time,
            forced_bid_close_time=data.forced_bid_close_time,
            status=AuctionStatus.ACTIVE,
            created_at=now,
        )
        rfq.config = RFQConfig(**data.config.model_dump())
        rfq.quotes = []
        c = data.config
        rfq.activity_logs = [
            ActivityLog(
                rfq_id=rfq_id,
                event_type=EventType.RFQ_CREATED,
                description=(
                    f"British Auction created. Trigger window X={c.trigger_window_minutes} min, "
                    f"extension Y={c.extension_duration_minutes} min, rule={c.trigger_type.value}."
                ),
                created_at=now,
            )
        ]
        session.add(rfq)
        await session.commit()
        await self.bus.publish(
            AuctionEvent("RFQ_CREATED", rfq_id, f"New RFQ {rfq_id}: {rfq.rfq_name}", build_detail(rfq, now).model_dump(mode="json"))
        )
        return rfq

    # ----------------------------------------------------------------- read
    async def list_rfqs(self, session: AsyncSession, status: AuctionStatus | None = None) -> list[RFQ]:
        return await RFQRepository(session).list_all(status)

    async def get_rfq(self, session: AsyncSession, rfq_id: str) -> RFQ:
        rfq = await RFQRepository(session).get(rfq_id)
        if not rfq:
            raise NotFoundError(f"RFQ {rfq_id} not found")
        return rfq

    # --------------------------------------------------------------- bidding
    async def submit_quote(self, session: AsyncSession, rfq_id: str, data: QuoteCreate) -> SubmitResult:
        events: list[AuctionEvent] = []
        async with self._locks[rfq_id]:
            repo = RFQRepository(session)
            rfq = await repo.get(rfq_id)  # loaded *inside* the lock so we see the latest close time
            if not rfq:
                raise NotFoundError(f"RFQ {rfq_id} not found")
            now = self.clock()

            # --- pre-submission validation -----------------------------------
            if rfq.status == AuctionStatus.ACTIVE and now >= rfq.bid_close_time:
                # The monitor hasn't caught up yet: close it now so the answer is always correct.
                events.append(await self._close(session, rfq, now))
                await session.commit()
                await self._publish(events)
                raise AuctionNotOpenError(f"Auction is {rfq.status.value}: bidding has ended")
            if rfq.status != AuctionStatus.ACTIVE:
                raise AuctionNotOpenError(f"Auction is {rfq.status.value}: bidding has ended")
            if now < rfq.bid_start_time:
                raise AuctionNotOpenError("Bidding has not started yet")
            if data.validity_date < now.date():
                raise BidRuleError("validity_date cannot be in the past")

            total = data.freight_charges + data.origin_charges + data.destination_charges
            before = bids_of(rfq)
            mine = [b for b in before if b.carrier.strip().lower() == data.carrier_name.strip().lower()]
            if mine and total >= min(b.total for b in mine):
                best = min(b.total for b in mine)
                raise BidRuleError(f"A new bid must be lower than your current best bid of {_money(best)}")

            # --- persist quote ------------------------------------------------
            quote = Quote(
                id=f"Q-{uuid.uuid4().hex[:8].upper()}",
                rfq_id=rfq.id,
                carrier_name=data.carrier_name.strip(),
                freight_charges=data.freight_charges,
                origin_charges=data.origin_charges,
                destination_charges=data.destination_charges,
                total_price=total,
                transit_time_days=data.transit_time_days,
                validity_date=data.validity_date,
                submitted_at=now,
            )
            rfq.quotes.append(quote)
            after = bids_of(rfq)

            # --- extension engine --------------------------------------------
            cfg = rfq.config
            decision = decide_extension(
                trigger=cfg.trigger_type,
                window_minutes=cfg.trigger_window_minutes,
                extension_minutes=cfg.extension_duration_minutes,
                now=now,
                close_time=rfq.bid_close_time,
                forced_close_time=rfq.forced_bid_close_time,
                before=before,
                after=after,
                bidder=quote.carrier_name,
            )

            ranked = rank_bids(after)
            my_rank = next(i for i, b in enumerate(ranked, 1) if b.ref is quote or b.carrier.lower() == quote.carrier_name.lower())
            old_ranked = rank_bids(before)
            old_rank = next((i for i, b in enumerate(old_ranked, 1) if b.carrier.lower() == quote.carrier_name.lower()), None)

            rfq.activity_logs.append(
                ActivityLog(
                    rfq_id=rfq.id,
                    event_type=EventType.BID_SUBMITTED,
                    description=(
                        f"{quote.carrier_name} submitted {_money(total)} "
                        f"(freight {_money(quote.freight_charges)} + origin {_money(quote.origin_charges)} "
                        f"+ destination {_money(quote.destination_charges)}) -> now L{my_rank}"
                        + (f", was L{old_rank}" if old_rank else ", new supplier")
                        + "."
                    ),
                    created_at=now,
                )
            )

            message = f"{quote.carrier_name} is now L{my_rank} at {_money(total)}."
            old_close = rfq.bid_close_time
            if decision.extended:
                rfq.bid_close_time = decision.new_close_time
                added = int((decision.new_close_time - old_close).total_seconds() // 60)
                capped = " (capped at the forced close time)" if decision.blocked_by_cap else ""
                desc = f"Auction extended by {added} min{capped}. Reason: {decision.reason}."
                rfq.activity_logs.append(
                    ActivityLog(
                        rfq_id=rfq.id,
                        event_type=EventType.AUCTION_EXTENDED,
                        description=desc,
                        previous_close_time=old_close,
                        new_close_time=decision.new_close_time,
                        created_at=now,
                    )
                )
                message += f" Auction extended by {added} min{capped}."
            elif decision.blocked_by_cap:
                rfq.activity_logs.append(
                    ActivityLog(
                        rfq_id=rfq.id,
                        event_type=EventType.EXTENSION_BLOCKED,
                        description=f"Extension trigger fired ({decision.reason}) but the forced close time has been reached; no extension applied.",
                        previous_close_time=old_close,
                        new_close_time=old_close,
                        created_at=now,
                    )
                )
                message += " Extension blocked: forced close time reached."

            await session.commit()

            snapshot = build_detail(rfq, now).model_dump(mode="json")
            events.append(
                AuctionEvent(
                    "BID_SUBMITTED",
                    rfq.id,
                    message,
                    snapshot,
                    {"carrier": quote.carrier_name, "total_price": float(total), "rank": my_rank, "previous_rank": old_rank},
                )
            )
            if old_ranked and [b.carrier.lower() for b in old_ranked] != [b.carrier.lower() for b in ranked][: len(old_ranked)]:
                events.append(AuctionEvent("RANK_SHIFT", rfq.id, "Supplier ranking changed.", snapshot))
            if decision.extended:
                events.append(
                    AuctionEvent(
                        "AUCTION_EXTENDED",
                        rfq.id,
                        f"Auction extended: {decision.reason}.",
                        snapshot,
                        {"new_close_time": snapshot["bid_close_time"], "capped": decision.blocked_by_cap},
                    )
                )
        await self._publish(events)
        return SubmitResult(rfq, quote, decision, message)

    # -------------------------------------------------------------- closing
    async def _close(self, session: AsyncSession, rfq: RFQ, now: datetime) -> AuctionEvent:
        new_status = AuctionStatus(closing_status_for(rfq.bid_close_time, rfq.forced_bid_close_time))
        rfq.status = new_status
        why = (
            "forced close time (hard cap) reached"
            if new_status == AuctionStatus.FORCE_CLOSED
            else "bid close time reached"
        )
        rfq.activity_logs.append(
            ActivityLog(
                rfq_id=rfq.id,
                event_type=EventType.STATUS_CHANGED,
                description=f"Auction {new_status.value.replace('_', ' ').lower()}: {why}. Bidding is now closed.",
                created_at=now,
            )
        )
        await session.flush()  # assigns log ids before the snapshot is built
        ranked = rank_bids(bids_of(rfq))
        winner = f" Leading supplier: {ranked[0].carrier} at {_money(ranked[0].total)}." if ranked else " No bids were received."
        return AuctionEvent(
            "AUCTION_CLOSED",
            rfq.id,
            f"Auction {new_status.value.replace('_', ' ').lower()}.{winner}",
            build_detail(rfq, now).model_dump(mode="json"),
            {"status": new_status.value},
        )

    async def close_due_auctions(self, session_factory) -> list[str]:
        """Called by the background monitor. Closes every ACTIVE auction whose time is up."""
        now = self.clock()
        async with session_factory() as s:
            due = await RFQRepository(s).due_for_closing(now)
        closed: list[str] = []
        for rfq_id in due:
            async with self._locks[rfq_id]:
                async with session_factory() as s:  # fresh session => fresh state under the lock
                    rfq = await RFQRepository(s).get(rfq_id)
                    if not rfq or rfq.status != AuctionStatus.ACTIVE or now < rfq.bid_close_time:
                        continue
                    ev = await self._close(s, rfq, now)
                    await s.commit()
            await self._publish([ev])
            closed.append(rfq_id)
        return closed

    async def _publish(self, events: list[AuctionEvent]) -> None:
        for e in events:
            await self.bus.publish(e)
