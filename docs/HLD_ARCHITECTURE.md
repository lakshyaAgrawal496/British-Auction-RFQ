# High-Level Design: British Auction RFQ System

## 1. Purpose

A reverse-auction (procurement) system where suppliers bid *down* on a buyer's freight RFQ. To stop last-second
"sniping", the auction **extends automatically** when qualifying bid activity happens close to the deadline,
but never past a fixed **Forced Bid Close Time**.

| Term | Meaning |
|---|---|
| **X** | Trigger window: the last X minutes before the current close time |
| **Y** | Extension: minutes added to the close time when a trigger fires |
| **Bid close time** | Dynamic. Starts at the configured value, moves later with each extension |
| **Forced close time** | Immutable hard cap. No extension can pass it |
| **L1, L2, ...** | Suppliers ranked by price, lowest first |

## 2. Architecture

```
 Browser (vanilla JS modules)                                   
 ┌───────────────┬──────────────────┬────────────────────┐
 │ Auction list  │ Auction details  │ Create RFQ form    │
 └──────┬────────┴────────┬─────────┴────────────────────┘
        │ REST /api/v1    │ WebSocket /ws/rfqs[/{id}]
┌───────▼─────────────────▼───────────────────────────────────────────┐
│ API layer         api/routes.py   (FastAPI routers, validation,     │
│                                    error mapping)                   │
├─────────────────────────────────────────────────────────────────────┤
│ Service layer     services/auction_service.py                        │
│                   - orchestrates a bid: validate → rank → decide    │
│                     extension → persist → publish events            │
│                   - per-RFQ asyncio lock (no racing bids)           │
│                   services/auction_engine.py  (PURE business rules) │
│                   services/events.py          (in-process EventBus) │
├──────────────────────┬──────────────────────────────────────────────┤
│ Realtime layer       │ Background task                              │
│ realtime/manager.py  │ tasks/monitor.py                             │
│ WebSocket rooms,     │ every 1s: close auctions whose (extended)    │
│ subscribes to bus    │ close time has passed                        │
├──────────────────────┴──────────────────────────────────────────────┤
│ Repository layer  repositories/rfq_repository.py                    │
├─────────────────────────────────────────────────────────────────────┤
│ Persistence       models/ (SQLAlchemy 2 async)  →  SQLite           │
└─────────────────────────────────────────────────────────────────────┘
```

### Why these layers

* **`auction_engine.py` is pure** (no DB, no clock, no I/O). Every business rule is unit-tested in milliseconds.
* **Services never import WebSockets.** They publish `AuctionEvent`s on an `EventBus`; the realtime layer subscribes.
  Swapping to Redis pub/sub for multiple server processes means replacing the bus, not the business logic.
* **Repositories** are the only code that writes SQL, so moving from SQLite to PostgreSQL is a config change
  (`RFQ_DATABASE_URL`).

## 3. Data model

```
rfqs 1 ──── 1 rfq_configs
  │
  ├──── * quotes
  └──── * activity_logs
```

| Table | Key columns |
|---|---|
| `rfqs` | `id`, `rfq_name`, `origin`, `destination`, `pickup_date`, `bid_start_time`, `bid_close_time` (dynamic), `original_bid_close_time`, `forced_bid_close_time` (fixed), `status` (`ACTIVE`/`CLOSED`/`FORCE_CLOSED`), `created_at` |
| `rfq_configs` | `rfq_id` (unique FK), `trigger_window_minutes` (X), `extension_duration_minutes` (Y), `trigger_type` (`ANY_BID`/`ANY_RANK_CHANGE`/`L1_RANK_CHANGE`) |
| `quotes` | `rfq_id`, `carrier_name`, `freight_charges`, `origin_charges`, `destination_charges`, `total_price`, `transit_time_days`, `validity_date`, `submitted_at` |
| `activity_logs` | `rfq_id`, `event_type` (`RFQ_CREATED`/`BID_SUBMITTED`/`AUCTION_EXTENDED`/`EXTENSION_BLOCKED`/`STATUS_CHANGED`), `description`, `previous_close_time`, `new_close_time`, `created_at` |

All timestamps are stored as **UTC**; the API emits ISO-8601 with `Z`; the browser renders local time.

## 4. Core algorithm: submitting a quote

```
under the RFQ's lock:
  load RFQ (fresh)
  reject if status != ACTIVE, now < start, or now >= close   (a late bid also closes the auction)
  reject if supplier's new total is not lower than its own best bid
  before = ranking(existing quotes);  after = ranking(existing + new)
  if close - X <= now < close:                       # inside trigger window
      triggered = rule(before, after)                # see below
      if triggered:
          new_close = min(close + Y, forced_close)   # hard cap
          if new_close > close: save it, log AUCTION_EXTENDED (old → new, reason)
          else:                 log EXTENSION_BLOCKED
  log BID_SUBMITTED, commit, publish events (BID_SUBMITTED, RANK_SHIFT, AUCTION_EXTENDED)
```

### Trigger rules

| Rule | Fires when (inside the last X minutes) |
|---|---|
| `ANY_BID` | any valid quote is submitted |
| `ANY_RANK_CHANGE` | an already-ranked supplier changes position (or the very first bid arrives). A new supplier entering at the bottom moves nobody, so it does **not** fire |
| `L1_RANK_CHANGE` | a *different* supplier becomes L1 (or the first bid arrives). The current leader lowering its own price does **not** fire |

### Ranking

* Each supplier is ranked by its **best** (lowest) total price.
* Ties: the supplier who reached that price first ranks higher.

### Closing

The monitor (and any late bid) closes an auction when `now >= bid_close_time`:
`FORCE_CLOSED` if the close time had been extended all the way to the forced close time, else `CLOSED`.

## 5. API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/rfqs` | Create RFQ with British auction rules |
| `GET` | `/api/v1/rfqs?status=` | List: status, current L1, close times |
| `GET` | `/api/v1/rfqs/{id}` | Details: config, ranked quotes (L1, L2, ...), audit log |
| `POST` | `/api/v1/rfqs/{id}/quotes` | Submit a quote, runs the extension engine |
| `WS` | `/ws/rfqs/{id}` | Live events for one auction |
| `WS` | `/ws/rfqs` | Live events for all auctions (listing page) |

Events: `RFQ_CREATED`, `BID_SUBMITTED`, `RANK_SHIFT`, `AUCTION_EXTENDED`, `AUCTION_CLOSED`.
Each carries a full RFQ snapshot, so clients just re-render (no fragile partial patching).

HTTP errors: `404` unknown RFQ, `409` auction not open (not started / closed), `422` validation or bidding-rule failure.

## 6. Correctness and concurrency

* Two bids arriving together are serialised by a per-RFQ lock; each sees the close time left by the previous one.
* Deadlines are decided by the **server clock** only. The browser syncs to the server's `server_time` for countdowns.
* A bid that arrives after the deadline but before the monitor ticks is still rejected (and closes the auction).
* The hard cap is enforced in one place (`decide_extension`) and covered by tests.

## 7. Known limits / production path

| Today | For production |
|---|---|
| SQLite, single process, in-process locks and event bus | PostgreSQL + `SELECT ... FOR UPDATE`, Redis pub/sub for events |
| No authentication; supplier name is typed in | Auth + roles (buyer / supplier), supplier identity from the token |
| Monitor polls every second | Fine up to thousands of auctions; or schedule one job per RFQ |
| Money in SQLite `NUMERIC` (stored as float) | PostgreSQL `NUMERIC`, or integer minor units |
