"""End-to-end API tests with a controllable clock."""
from datetime import timedelta

from .conftest import quote_payload, rfq_payload


async def create(ctx, **kw):
    r = await ctx.client.post("/api/v1/rfqs", json=rfq_payload(ctx.clock, **kw))
    assert r.status_code == 201, r.text
    return r.json()


async def bid(ctx, rfq_id, carrier, freight, expect=201):
    r = await ctx.client.post(f"/api/v1/rfqs/{rfq_id}/quotes", json=quote_payload(carrier, freight))
    assert r.status_code == expect, r.text
    return r.json()


async def test_create_validation(ctx):
    p = rfq_payload(ctx.clock)
    p["forced_bid_close_time"] = p["bid_close_time"]  # must be strictly after
    assert (await ctx.client.post("/api/v1/rfqs", json=p)).status_code == 422
    p = rfq_payload(ctx.clock)
    p["config"]["trigger_window_minutes"] = 0
    assert (await ctx.client.post("/api/v1/rfqs", json=p)).status_code == 422
    p = rfq_payload(ctx.clock, close_min=-5, forced_min=10)
    p["bid_start_time"] = (ctx.clock.now - timedelta(minutes=30)).isoformat() + "Z"
    assert (await ctx.client.post("/api/v1/rfqs", json=p)).status_code == 422  # close in the past


async def test_listing_and_detail_with_ranking(ctx):
    rfq = await create(ctx)
    await bid(ctx, rfq["id"], "Alpha", 900)
    await bid(ctx, rfq["id"], "Beta", 700)
    await bid(ctx, rfq["id"], "Gamma", 800)
    detail = (await ctx.client.get(f"/api/v1/rfqs/{rfq['id']}")).json()
    assert [(q["rank_label"], q["carrier_name"]) for q in detail["ranked_quotes"]] == [("L1", "Beta"), ("L2", "Gamma"), ("L3", "Alpha")]
    assert detail["ranked_quotes"][0]["total_price"] == 900.0  # 700 + 100 + 100 breakdown total
    assert {"freight_charges", "origin_charges", "destination_charges"} <= detail["ranked_quotes"][0].keys()
    listing = (await ctx.client.get("/api/v1/rfqs")).json()
    assert listing[0]["current_l1_price"] == 900.0 and listing[0]["current_l1_carrier"] == "Beta"
    assert (await ctx.client.get("/api/v1/rfqs?status=CLOSED")).json() == []
    assert (await ctx.client.get("/api/v1/rfqs/NOPE")).status_code == 404


async def test_bid_outside_window_does_not_extend(ctx):
    rfq = await create(ctx)
    ctx.clock.advance(minutes=5)
    out = await bid(ctx, rfq["id"], "Alpha", 500)
    assert not out["extended"] and out["rfq"]["bid_close_time"] == rfq["bid_close_time"]


async def test_l1_change_in_window_extends_and_logs(ctx):
    rfq = await create(ctx)
    await bid(ctx, rfq["id"], "Alpha", 500)  # t=0, outside window
    ctx.clock.advance(minutes=25)  # window = last 10 min of a 30 min auction
    worse = await bid(ctx, rfq["id"], "Beta", 600)
    assert not worse["extended"]
    better = await bid(ctx, rfq["id"], "Beta", 400)
    assert better["extended"]
    assert better["rfq"]["bid_close_time"] == (ctx.clock.now.replace(minute=35)).isoformat() + "Z"
    log_types = [l["event_type"] for l in better["rfq"]["activity_logs"]]
    assert "AUCTION_EXTENDED" in log_types and log_types.count("BID_SUBMITTED") == 3
    ext = next(l for l in better["rfq"]["activity_logs"] if l["event_type"] == "AUCTION_EXTENDED")
    assert "took L1" in ext["description"] and ext["previous_close_time"] != ext["new_close_time"]
    assert any(e.type == "AUCTION_EXTENDED" for e in ctx.events)


async def test_extension_never_passes_forced_close(ctx):
    rfq = await create(ctx, trigger="ANY_BID", x=10, y=10, close_min=30, forced_min=35)
    ctx.clock.advance(minutes=25)
    out = await bid(ctx, rfq["id"], "Alpha", 500)
    assert out["rfq"]["bid_close_time"] == out["rfq"]["forced_bid_close_time"]  # 30+10 capped to 35
    ctx.clock.advance(minutes=8)  # now 33, still open (close = forced = 35)
    out = await bid(ctx, rfq["id"], "Beta", 400)
    assert not out["extended"] and out["extension_blocked"]
    assert out["rfq"]["bid_close_time"] == out["rfq"]["forced_bid_close_time"]
    assert "EXTENSION_BLOCKED" in [l["event_type"] for l in out["rfq"]["activity_logs"]]


async def test_close_states_and_rejection(ctx):
    # natural close
    a = await create(ctx)
    await bid(ctx, a["id"], "Alpha", 500)
    ctx.clock.advance(minutes=31)
    closed = await ctx.app.state.service.close_due_auctions(__import__("app.core.database", fromlist=["x"]).SessionLocal)
    assert a["id"] in closed
    assert (await ctx.client.get(f"/api/v1/rfqs/{a['id']}")).json()["status"] == "CLOSED"
    await bid(ctx, a["id"], "Beta", 100, expect=409)
    assert any(e.type == "AUCTION_CLOSED" for e in ctx.events)

    # ran into the hard cap
    f = await create(ctx, trigger="ANY_BID", x=10, y=20, close_min=30, forced_min=35)
    ctx.clock.advance(minutes=29)
    await bid(ctx, f["id"], "Alpha", 500)  # extends to the 35 min cap
    ctx.clock.advance(minutes=7)
    await ctx.app.state.service.close_due_auctions(__import__("app.core.database", fromlist=["x"]).SessionLocal)
    assert (await ctx.client.get(f"/api/v1/rfqs/{f['id']}")).json()["status"] == "FORCE_CLOSED"


async def test_bid_after_close_time_closes_lazily_without_monitor(ctx):
    rfq = await create(ctx)
    ctx.clock.advance(minutes=31)
    await bid(ctx, rfq["id"], "Alpha", 500, expect=409)
    assert (await ctx.client.get(f"/api/v1/rfqs/{rfq['id']}")).json()["status"] == "CLOSED"


async def test_supplier_must_lower_own_bid(ctx):
    rfq = await create(ctx)
    await bid(ctx, rfq["id"], "Alpha", 500)
    await bid(ctx, rfq["id"], "alpha", 500, expect=422)  # same price, case-insensitive name
    await bid(ctx, rfq["id"], "Alpha", 600, expect=422)
    await bid(ctx, rfq["id"], "Alpha", 450)


async def test_bid_before_start_rejected(ctx):
    p = rfq_payload(ctx.clock)
    p["bid_start_time"] = (ctx.clock.now + timedelta(minutes=5)).isoformat() + "Z"
    rfq = (await ctx.client.post("/api/v1/rfqs", json=p)).json()
    await bid(ctx, rfq["id"], "Alpha", 500, expect=409)


async def test_quote_validation(ctx):
    rfq = await create(ctx)
    bad = quote_payload("A", 0, 0, 0)
    assert (await ctx.client.post(f"/api/v1/rfqs/{rfq['id']}/quotes", json=bad)).status_code == 422
    bad = quote_payload("Alpha", -5)
    assert (await ctx.client.post(f"/api/v1/rfqs/{rfq['id']}/quotes", json=bad)).status_code == 422
