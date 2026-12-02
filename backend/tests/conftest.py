import os
import tempfile
from datetime import datetime, timedelta

import pytest
import pytest_asyncio

_db = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["RFQ_DATABASE_URL"] = f"sqlite+aiosqlite:///{_db}"

from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.core.database import SessionLocal, engine, init_db, Base  # noqa: E402
from app.main import create_app  # noqa: E402

T0 = datetime(2026, 12, 2, 10, 0, 0)


class FakeClock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


@pytest_asyncio.fixture
async def ctx():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await init_db()
    app = create_app(start_monitor=False)
    clock = FakeClock()
    app.state.service.clock = clock
    events = []

    async def capture(e):
        events.append(e)

    app.state.service.bus.subscribe(capture)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        yield type("Ctx", (), {"client": client, "clock": clock, "app": app, "events": events})


def iso(dt):
    return dt.isoformat() + "Z"


def rfq_payload(clock, trigger="L1_RANK_CHANGE", x=10, y=5, close_min=30, forced_min=45):
    return {
        "rfq_name": "Test lane Mumbai-Rotterdam",
        "origin": "Mumbai",
        "destination": "Rotterdam",
        "pickup_date": "2027-01-10",
        "bid_start_time": iso(clock.now),
        "bid_close_time": iso(clock.now + timedelta(minutes=close_min)),
        "forced_bid_close_time": iso(clock.now + timedelta(minutes=forced_min)),
        "config": {"trigger_window_minutes": x, "extension_duration_minutes": y, "trigger_type": trigger},
    }


def quote_payload(carrier, freight, origin=100, dest=100):
    return {
        "carrier_name": carrier,
        "freight_charges": freight,
        "origin_charges": origin,
        "destination_charges": dest,
        "transit_time_days": 20,
        "validity_date": "2027-02-01",
    }
