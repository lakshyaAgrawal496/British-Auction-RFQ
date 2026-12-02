"""Populate the database with demo auctions (times are relative to "now", so they are always live).

    python seed.py            # add demo data
    python seed.py --reset    # wipe all tables first
"""
import asyncio
import sys
import uuid
from datetime import timedelta
from decimal import Decimal

from app.core.clock import utcnow
from app.core.database import Base, SessionLocal, engine, init_db
from app.models import RFQ, ActivityLog, AuctionStatus, EventType, Quote, RFQConfig, TriggerType


def q(rfq_id, carrier, freight, origin, dest, days, at):
    f, o, d = Decimal(freight), Decimal(origin), Decimal(dest)
    return Quote(
        id=f"Q-{uuid.uuid4().hex[:8].upper()}", rfq_id=rfq_id, carrier_name=carrier, freight_charges=f,
        origin_charges=o, destination_charges=d, total_price=f + o + d, transit_time_days=days,
        validity_date=(at + timedelta(days=30)).date(), submitted_at=at,
    )


def make_rfq(now, name, origin, dest, *, start, close, forced, status, x, y, trigger, bids, original_close=None, extra_logs=()):
    rid = f"RFQ-{uuid.uuid4().hex[:8].upper()}"
    rfq = RFQ(
        id=rid, rfq_name=name, origin=origin, destination=dest, pickup_date=(now + timedelta(days=14)).date(),
        bid_start_time=now + start, bid_close_time=now + close, original_bid_close_time=now + (original_close or close),
        forced_bid_close_time=now + forced, status=status, created_at=now + start - timedelta(minutes=5),
    )
    rfq.config = RFQConfig(trigger_window_minutes=x, extension_duration_minutes=y, trigger_type=trigger)
    rfq.quotes = [q(rid, c, f, o, d, days, now + at) for c, f, o, d, days, at in bids]
    logs = [ActivityLog(rfq_id=rid, event_type=EventType.RFQ_CREATED, created_at=now + start,
                        description=f"British Auction created. Trigger window X={x} min, extension Y={y} min, rule={trigger.value}.")]
    for c, f, o, d, days, at in sorted(bids, key=lambda b: b[5]):
        logs.append(ActivityLog(rfq_id=rid, event_type=EventType.BID_SUBMITTED, created_at=now + at,
                                description=f"{c} submitted ${Decimal(f)+Decimal(o)+Decimal(d):,.2f} (freight ${Decimal(f):,.2f} + origin ${Decimal(o):,.2f} + destination ${Decimal(d):,.2f})."))
    for ev, desc, at, prev, new in extra_logs:
        logs.append(ActivityLog(rfq_id=rid, event_type=ev, description=desc, created_at=now + at,
                                previous_close_time=now + prev if prev else None, new_close_time=now + new if new else None))
    rfq.activity_logs = logs
    return rfq


async def main(reset: bool):
    if reset:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
    await init_db()
    now = utcnow().replace(microsecond=0)
    m = lambda n: timedelta(minutes=n)
    T = TriggerType
    rfqs = [
        # Closes in ~4 min with a 3 min trigger window -> try an underbid in a minute or two.
        make_rfq(now, "Ocean FCL 40' HC: Nhava Sheva to Rotterdam", "Nhava Sheva (INNSA)", "Rotterdam (NLRTM)",
                 start=-m(40), close=m(4), forced=m(16), status=AuctionStatus.ACTIVE, x=3, y=2, trigger=T.L1_RANK_CHANGE,
                 bids=[("Maersk Line", 2600, 450, 400, 24, -m(30)), ("Hapag-Lloyd", 2750, 420, 410, 25, -m(20)),
                       ("MSC", 2850, 400, 420, 27, -m(12)), ("CMA CGM", 2950, 460, 450, 22, -m(6))]),
        make_rfq(now, "Air freight 12 pallets: Delhi to Frankfurt", "Delhi (DEL)", "Frankfurt (FRA)",
                 start=-m(30), close=m(10), forced=m(25), status=AuctionStatus.ACTIVE, x=5, y=3, trigger=T.ANY_RANK_CHANGE,
                 bids=[("Lufthansa Cargo", 5100, 300, 500, 3, -m(15)), ("Emirates SkyCargo", 5350, 280, 480, 4, -m(9))]),
        make_rfq(now, "Road haul 32T: Noida to Bengaluru", "Noida", "Peenya, Bengaluru",
                 start=-m(5), close=m(25), forced=m(45), status=AuctionStatus.ACTIVE, x=5, y=5, trigger=T.ANY_BID, bids=[]),
        make_rfq(now, "Reefer container: Chennai to Singapore", "Chennai (INMAA)", "Singapore (SGSIN)",
                 start=-m(120), close=-m(60), forced=-m(30), status=AuctionStatus.CLOSED, x=10, y=5, trigger=T.L1_RANK_CHANGE,
                 bids=[("Evergreen", 3100, 300, 250, 9, -m(90)), ("ONE", 3000, 320, 260, 10, -m(75))],
                 extra_logs=[(EventType.STATUS_CHANGED, "Auction closed: bid close time reached. Bidding is now closed.", -m(60), None, None)]),
        make_rfq(now, "LCL consolidation: Mundra to Jebel Ali", "Mundra (INMUN)", "Jebel Ali (AEJEA)",
                 start=-m(180), close=-m(90), forced=-m(90), original_close=-m(150), status=AuctionStatus.FORCE_CLOSED,
                 x=15, y=30, trigger=T.ANY_BID,
                 bids=[("Transworld", 900, 80, 70, 6, -m(155)), ("Gulf Agency", 880, 90, 60, 7, -m(130)), ("Allcargo", 860, 85, 70, 6, -m(100))],
                 extra_logs=[(EventType.AUCTION_EXTENDED, "Auction extended by 30 min. Reason: bid received inside the trigger window.", -m(155), -m(150), -m(120)),
                             (EventType.AUCTION_EXTENDED, "Auction extended by 30 min (capped at the forced close time). Reason: bid received inside the trigger window.", -m(130), -m(120), -m(90)),
                             (EventType.STATUS_CHANGED, "Auction force closed: forced close time (hard cap) reached. Bidding is now closed.", -m(90), None, None)]),
    ]
    async with SessionLocal() as s:
        s.add_all(rfqs)
        await s.commit()
    print(f"Seeded {len(rfqs)} RFQs: {', '.join(r.id for r in rfqs)}")


if __name__ == "__main__":
    asyncio.run(main("--reset" in sys.argv))
