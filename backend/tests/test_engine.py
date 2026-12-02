"""Pure-rule tests: no DB, no HTTP."""
from datetime import datetime, timedelta
from decimal import Decimal

from app.models.enums import TriggerType
from app.services.auction_engine import Bid, decide_extension, in_trigger_window, rank_bids

T = datetime(2026, 12, 2, 10, 0)
CLOSE = T + timedelta(minutes=30)
FORCED = T + timedelta(minutes=45)


def b(name, total, minute=0):
    return Bid(name, Decimal(total), T + timedelta(minutes=minute))


def decide(trigger, before, after, now_min=25, bidder="C", x=10, y=5, close=CLOSE):
    return decide_extension(
        trigger=trigger, window_minutes=x, extension_minutes=y, now=T + timedelta(minutes=now_min),
        close_time=close, forced_close_time=FORCED, before=before, after=after, bidder=bidder,
    )


def test_rank_uses_best_bid_per_supplier_and_breaks_ties_by_time():
    ranked = rank_bids([b("A", 500, 1), b("B", 400, 2), b("A", 450, 3), b("C", 400, 1)])
    assert [(x.carrier, x.total) for x in ranked] == [("C", 400), ("B", 400), ("A", 450)]


def test_window_boundaries():
    assert in_trigger_window(CLOSE - timedelta(minutes=10), CLOSE, 10)  # inclusive start
    assert not in_trigger_window(CLOSE - timedelta(minutes=10, seconds=1), CLOSE, 10)
    assert not in_trigger_window(CLOSE, CLOSE, 10)  # close instant itself is closed


def test_outside_window_never_extends():
    before = [b("A", 500)]
    d = decide(TriggerType.ANY_BID, before, before + [b("B", 400, 5)], now_min=10)
    assert not d.in_window and not d.extended and d.new_close_time == CLOSE


def test_any_bid_extends_even_with_worse_price():
    before = [b("A", 500)]
    d = decide(TriggerType.ANY_BID, before, before + [b("B", 900, 25)])
    assert d.extended and d.new_close_time == CLOSE + timedelta(minutes=5)


def test_l1_rule_requires_new_leader():
    before = [b("A", 500), b("B", 600)]
    worse = decide(TriggerType.L1_RANK_CHANGE, before, before + [b("C", 550, 25)])
    assert worse.in_window and not worse.triggered and not worse.extended
    better = decide(TriggerType.L1_RANK_CHANGE, before, before + [b("C", 450, 25)])
    assert better.extended


def test_l1_rule_leader_improving_own_bid_is_not_a_rank_change():
    before = [b("A", 500), b("B", 600)]
    d = decide(TriggerType.L1_RANK_CHANGE, before, before + [b("A", 480, 25)], bidder="A")
    assert not d.triggered


def test_any_rank_change_new_supplier_at_bottom_is_not_a_change():
    before = [b("A", 500), b("B", 600)]
    d = decide(TriggerType.ANY_RANK_CHANGE, before, before + [b("C", 700, 25)])
    assert not d.triggered


def test_any_rank_change_detects_lower_rank_shift():
    before = [b("A", 500), b("B", 600), b("C", 700)]
    d = decide(TriggerType.ANY_RANK_CHANGE, before, before + [b("C", 550, 25)], bidder="C")  # C: L3 -> L2
    assert d.extended


def test_any_rank_change_price_cut_without_position_change_does_not_extend():
    before = [b("A", 500), b("B", 600)]
    d = decide(TriggerType.ANY_RANK_CHANGE, before, before + [b("B", 550, 25)], bidder="B")
    assert not d.triggered


def test_extension_is_capped_at_forced_close():
    close = FORCED - timedelta(minutes=2)
    before = [b("A", 500)]
    d = decide(TriggerType.ANY_BID, before, before + [b("B", 400, 42)], now_min=42, close=close)
    assert d.extended and d.new_close_time == FORCED and d.blocked_by_cap


def test_no_extension_when_already_at_forced_close():
    before = [b("A", 500)]
    d = decide(TriggerType.ANY_BID, before, before + [b("B", 400, 44)], now_min=44, close=FORCED)
    assert d.triggered and not d.extended and d.blocked_by_cap and d.new_close_time == FORCED
