# British Auction RFQ System

Reverse-auction RFQ platform with **anti-sniping time extensions**, a **hard forced-close cap**, live ranking, and a full audit trail.

* Backend: Python, FastAPI, SQLAlchemy 2 (async), SQLite, WebSockets
* Frontend: plain HTML/CSS/JavaScript (ES modules). **No build step, no Node, no CDN.**
* Design doc: [`docs/HLD_ARCHITECTURE.md`](docs/HLD_ARCHITECTURE.md)

## Run it

You need **Python 3.10 or newer** (developed and tested on 3.13).

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python seed.py --reset             # optional: demo auctions
uvicorn app.main:app --port 8000
```

Open **http://localhost:8000**. The API serves the frontend too, so there is nothing else to start.
Interactive API docs: http://localhost:8000/docs

> Run with a **single worker** (the default). Locks and the event bus are in-process. See the HLD for the multi-worker path.

## Try the extension logic in 2 minutes

1. Click **+ New RFQ**, press **Quick demo** (closes in 5 min, hard cap at 12 min, X=2, Y=1), publish.
2. Open the same auction in two browser tabs.
3. Wait until the page shows the amber *trigger window*, then submit a lower quote as a new supplier.
4. Both tabs update live: the close time moves out by Y minutes, the audit trail explains why.
5. Keep underbidding: the close time stops at the forced close time, and the auction ends as **FORCE CLOSED**.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

22 tests: pure rule tests (ranking, window edges, all 3 trigger rules, hard cap), API tests with a fake clock
(validation, extension, closing, late bids), and a WebSocket broadcast test.

## Project layout

```
british_auction_rfq/
├── backend/
│   ├── app/
│   │   ├── core/           config, DB engine/session, clock, domain errors
│   │   ├── models/         SQLAlchemy tables + enums
│   │   ├── schemas/        Pydantic request/response models
│   │   ├── repositories/   all DB queries
│   │   ├── services/       auction_engine (pure rules), auction_service (orchestration), events, presenter
│   │   ├── realtime/       WebSocket connection manager
│   │   ├── tasks/          background auction-closing monitor
│   │   ├── api/            REST + WebSocket routes
│   │   └── main.py         app factory, wiring, static frontend
│   ├── tests/
│   ├── seed.py
│   └── requirements*.txt
├── frontend/               index.html, css/, js/ (api, realtime, utils, views/)
└── docs/HLD_ARCHITECTURE.md
```

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `RFQ_DATABASE_URL` | `sqlite+aiosqlite:///backend/british_auction.db` | Any async SQLAlchemy URL |
| `RFQ_MONITOR_INTERVAL_SECONDS` | `1.0` | How often closing is checked |

## Rules I had to interpret (change in `services/auction_engine.py` if you disagree)

* **L1 rank change** = a *different* supplier becomes L1. The leader cutting its own price does not extend.
* **Any rank change** = an already-ranked supplier moves position. A new supplier landing last does not extend.
* The **first bid** counts as creating L1, so it triggers under both rank rules if it lands in the window.
* A supplier's new quote must be **lower than its own previous best**.
* `FORCE_CLOSED` = the auction ran to the forced close time; otherwise `CLOSED`.
* Supplier ranking uses each supplier's best bid; ties go to whoever bid that price first.
