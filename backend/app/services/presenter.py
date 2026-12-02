"""Turns ORM objects into API schemas (adds ranks, L1 info, server time)."""

from __future__ import annotations

from datetime import datetime

from ..models import RFQ, Quote
from ..schemas import ActivityLogOut, QuoteOut, RFQDetailOut, RFQSummaryOut
from ..schemas.rfq import RFQConfigOut
from .auction_engine import Bid, rank_bids


def bids_of(rfq: RFQ) -> list[Bid]:
    return [Bid(q.carrier_name, q.total_price, q.submitted_at, q) for q in rfq.quotes]


def quote_out(q: Quote, rank: int | None = None) -> QuoteOut:
    out = QuoteOut.model_validate(q, from_attributes=True)
    if rank:
        out.rank, out.rank_label = rank, f"L{rank}"
    return out


def ranked_quotes(rfq: RFQ) -> list[QuoteOut]:
    return [quote_out(b.ref, i) for i, b in enumerate(rank_bids(bids_of(rfq)), start=1)]


def build_summary(rfq: RFQ, now: datetime) -> RFQSummaryOut:
    ranked = rank_bids(bids_of(rfq))
    l1 = ranked[0] if ranked else None
    return RFQSummaryOut(
        id=rfq.id,
        rfq_name=rfq.rfq_name,
        origin=rfq.origin,
        destination=rfq.destination,
        pickup_date=rfq.pickup_date,
        bid_start_time=rfq.bid_start_time,
        bid_close_time=rfq.bid_close_time,
        forced_bid_close_time=rfq.forced_bid_close_time,
        status=rfq.status,
        config=RFQConfigOut.model_validate(rfq.config, from_attributes=True),
        current_l1_price=l1.total if l1 else None,
        current_l1_carrier=l1.carrier if l1 else None,
        supplier_count=len(ranked),
        quote_count=len(rfq.quotes),
        server_time=now,
    )


def build_detail(rfq: RFQ, now: datetime) -> RFQDetailOut:
    logs = sorted(rfq.activity_logs, key=lambda l: (l.created_at, l.id), reverse=True)
    summary = build_summary(rfq, now)
    return RFQDetailOut(
        **{k: getattr(summary, k) for k in RFQSummaryOut.model_fields},
        original_bid_close_time=rfq.original_bid_close_time,
        ranked_quotes=ranked_quotes(rfq),
        activity_logs=[ActivityLogOut.model_validate(l, from_attributes=True) for l in logs],
    )
