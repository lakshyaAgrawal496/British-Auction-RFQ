from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, PlainSerializer, model_validator

from ..models.enums import AuctionStatus, EventType, TriggerType


def _to_naive_utc(v):
    if isinstance(v, str):
        v = datetime.fromisoformat(v.replace("Z", "+00:00"))
    if isinstance(v, datetime) and v.tzinfo is not None:
        v = v.astimezone(timezone.utc).replace(tzinfo=None)
    return v


def _ser_dt(v: datetime) -> str:
    return v.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


# Naive-UTC internally, ISO-8601 with "Z" on the wire.
UTCDateTime = Annotated[datetime, BeforeValidator(_to_naive_utc), PlainSerializer(_ser_dt, return_type=str)]
Money = Annotated[
    Decimal,
    Field(ge=0, max_digits=12, decimal_places=2),
    PlainSerializer(lambda v: float(v), return_type=float),
]
MoneyOut = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float)]


class RFQConfigIn(BaseModel):
    trigger_window_minutes: int = Field(ge=1, le=1440, description="X: window before close")
    extension_duration_minutes: int = Field(ge=1, le=1440, description="Y: minutes added per trigger")
    trigger_type: TriggerType


class RFQConfigOut(RFQConfigIn):
    pass


class RFQCreate(BaseModel):
    rfq_name: str = Field(min_length=3, max_length=255)
    origin: str = Field(default="", max_length=255)
    destination: str = Field(default="", max_length=255)
    pickup_date: date
    bid_start_time: UTCDateTime
    bid_close_time: UTCDateTime
    forced_bid_close_time: UTCDateTime
    config: RFQConfigIn

    @model_validator(mode="after")
    def _check_times(self):
        if not self.bid_start_time < self.bid_close_time:
            raise ValueError("bid_close_time must be after bid_start_time")
        if not self.forced_bid_close_time > self.bid_close_time:
            raise ValueError("forced_bid_close_time must be after bid_close_time")
        return self


class QuoteCreate(BaseModel):
    carrier_name: str = Field(min_length=2, max_length=255)
    freight_charges: Money
    origin_charges: Money
    destination_charges: Money
    transit_time_days: int = Field(ge=1, le=365)
    validity_date: date

    @model_validator(mode="after")
    def _positive_total(self):
        if self.freight_charges + self.origin_charges + self.destination_charges <= 0:
            raise ValueError("total price must be greater than zero")
        return self


class QuoteOut(BaseModel):
    id: str
    carrier_name: str
    freight_charges: MoneyOut
    origin_charges: MoneyOut
    destination_charges: MoneyOut
    total_price: MoneyOut
    transit_time_days: int
    validity_date: date
    submitted_at: UTCDateTime
    rank: int | None = None
    rank_label: str | None = None


class ActivityLogOut(BaseModel):
    id: int
    event_type: EventType
    description: str
    previous_close_time: UTCDateTime | None = None
    new_close_time: UTCDateTime | None = None
    created_at: UTCDateTime


class RFQSummaryOut(BaseModel):
    id: str
    rfq_name: str
    origin: str
    destination: str
    pickup_date: date
    bid_start_time: UTCDateTime
    bid_close_time: UTCDateTime
    forced_bid_close_time: UTCDateTime
    status: AuctionStatus
    config: RFQConfigOut
    current_l1_price: MoneyOut | None = None
    current_l1_carrier: str | None = None
    supplier_count: int = 0
    quote_count: int = 0
    server_time: UTCDateTime


class RFQDetailOut(RFQSummaryOut):
    original_bid_close_time: UTCDateTime
    ranked_quotes: list[QuoteOut]
    activity_logs: list[ActivityLogOut]


class SubmitQuoteOut(BaseModel):
    quote: QuoteOut
    extended: bool
    extension_blocked: bool
    message: str
    rfq: RFQDetailOut
