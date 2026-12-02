"""Pure British Auction rules. No database, no clock, no I/O: easy to unit test.

Terminology
    X  trigger window (minutes before close in which activity can extend the auction)
    Y  extension duration (minutes added when a trigger fires)
    L1 lowest-priced supplier, L2 second lowest, ...

Ranking rules
    * A supplier is ranked by its best (lowest) total price.
    * Ties are broken by who reached that price first (earlier submission ranks higher).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Sequence

from ..models.enums import TriggerType


@dataclass(frozen=True)
class Bid:
    carrier: str
    total: Decimal
    submitted_at: datetime
    ref: object = None  # optional back-reference to the ORM Quote


@dataclass(frozen=True)
class ExtensionDecision:
    in_window: bool
    triggered: bool
    extended: bool
    blocked_by_cap: bool
    new_close_time: datetime
    reason: str


def rank_bids(bids: Sequence[Bid]) -> list[Bid]:
    """Best bid per supplier, ordered L1, L2, ..."""
    best: dict[str, Bid] = {}
    for b in bids:
        key = b.carrier.strip().lower()
        cur = best.get(key)
        if cur is None or (b.total, b.submitted_at) < (cur.total, cur.submitted_at):
            best[key] = b
    return sorted(best.values(), key=lambda b: (b.total, b.submitted_at))


def in_trigger_window(now: datetime, close_time: datetime, window_minutes: int) -> bool:
    """True if now is in [close - X, close)."""
    return close_time - timedelta(minutes=window_minutes) <= now < close_time


def _order(bids: Sequence[Bid]) -> list[str]:
    return [b.carrier.strip().lower() for b in rank_bids(bids)]


def is_triggered(trigger: TriggerType, before: Sequence[Bid], after: Sequence[Bid], bidder: str) -> tuple[bool, str]:
    """Does the new bid satisfy the configured extension rule? Returns (triggered, reason)."""
    old, new = _order(before), _order(after)
    me = bidder.strip().lower()
    old_l1 = rank_bids(before)[0] if before else None
    new_l1 = rank_bids(after)[0]

    if trigger == TriggerType.ANY_BID:
        return True, f"bid received from {bidder} inside the trigger window"

    if trigger == TriggerType.L1_RANK_CHANGE:
        # A new lowest price taken by a different supplier, or by the leader improving?
        # The brief says "a new lowest bidder (L1)". We trigger when the L1 *supplier* changes
        # (including the very first bid, which creates L1).
        if old_l1 is None:
            return True, f"{bidder} became the first L1"
        if new_l1.carrier.strip().lower() != old_l1.carrier.strip().lower():
            return True, f"{bidder} took L1 from {old_l1.carrier}"
        return False, ""

    if trigger == TriggerType.ANY_RANK_CHANGE:
        if not old:
            return True, f"{bidder} entered as the first ranked supplier"
        # Rank change = some already-ranked supplier changed position.
        # A brand-new supplier landing at the bottom moves nobody, so it is not a rank change.
        moved = [c for c in old if new.index(c) != old.index(c)]
        if moved:
            return True, f"supplier ranking changed after {bidder}'s bid (new order: {', '.join(_pretty(after))})"
        return False, ""

    return False, ""


def _pretty(bids: Sequence[Bid]) -> list[str]:
    return [f"L{i} {b.carrier}" for i, b in enumerate(rank_bids(bids), start=1)]


def decide_extension(
    *,
    trigger: TriggerType,
    window_minutes: int,
    extension_minutes: int,
    now: datetime,
    close_time: datetime,
    forced_close_time: datetime,
    before: Sequence[Bid],
    after: Sequence[Bid],
    bidder: str,
) -> ExtensionDecision:
    """Decide whether the new bid extends the auction and to when. Never exceeds the forced close."""
    if not in_trigger_window(now, close_time, window_minutes):
        return ExtensionDecision(False, False, False, False, close_time, "")

    triggered, reason = is_triggered(trigger, before, after, bidder)
    if not triggered:
        return ExtensionDecision(True, False, False, False, close_time, "")

    target = close_time + timedelta(minutes=extension_minutes)
    final = min(target, forced_close_time)
    if final > close_time:
        return ExtensionDecision(True, True, True, final < target, final, reason)
    return ExtensionDecision(True, True, False, True, close_time, reason)


def closing_status_for(close_time: datetime, forced_close_time: datetime) -> str:
    """Status once an auction ends: FORCE_CLOSED if it ran all the way to the hard cap."""
    return "FORCE_CLOSED" if close_time >= forced_close_time else "CLOSED"
