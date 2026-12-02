"""WebSocket fan-out test using Starlette's TestClient (real app, real DB, real clock)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import create_app


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_bid_is_broadcast_to_rfq_room_and_global_room():
    now = datetime.now(timezone.utc)
    with TestClient(create_app(start_monitor=False)) as c:
        rfq = c.post("/api/v1/rfqs", json={
            "rfq_name": "WS test lane", "pickup_date": "2027-01-10",
            "bid_start_time": iso(now - timedelta(minutes=1)), "bid_close_time": iso(now + timedelta(minutes=5)),
            "forced_bid_close_time": iso(now + timedelta(minutes=20)),
            "config": {"trigger_window_minutes": 10, "extension_duration_minutes": 2, "trigger_type": "ANY_BID"},
        }).json()
        with c.websocket_connect(f"/ws/rfqs/{rfq['id']}") as room, c.websocket_connect("/ws/rfqs") as everything:
            r = c.post(f"/api/v1/rfqs/{rfq['id']}/quotes", json={
                "carrier_name": "Alpha", "freight_charges": 100, "origin_charges": 10, "destination_charges": 5,
                "transit_time_days": 5, "validity_date": "2027-02-01"})
            assert r.status_code == 201 and r.json()["extended"] is True
            types = [room.receive_json()["type"] for _ in range(2)]
            assert types == ["BID_SUBMITTED", "AUCTION_EXTENDED"]
            msg = everything.receive_json()
            assert msg["rfq_id"] == rfq["id"] and msg["snapshot"]["ranked_quotes"][0]["carrier_name"] == "Alpha"
