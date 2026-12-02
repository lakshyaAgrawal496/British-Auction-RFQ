from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.clock import utcnow
from ..core.database import Base
from .enums import AuctionStatus, EventType, TriggerType


class RFQ(Base):
    __tablename__ = "rfqs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    rfq_name: Mapped[str] = mapped_column(String(255))
    origin: Mapped[str] = mapped_column(String(255), default="")
    destination: Mapped[str] = mapped_column(String(255), default="")
    pickup_date: Mapped[date] = mapped_column(Date)
    bid_start_time: Mapped[datetime] = mapped_column(DateTime)
    # Dynamic: moves forward when an extension triggers.
    bid_close_time: Mapped[datetime] = mapped_column(DateTime)
    # Immutable hard cap. Never changes after creation.
    forced_bid_close_time: Mapped[datetime] = mapped_column(DateTime)
    original_bid_close_time: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[AuctionStatus] = mapped_column(
        Enum(AuctionStatus, native_enum=False, length=20), default=AuctionStatus.ACTIVE, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    config: Mapped["RFQConfig"] = relationship(
        back_populates="rfq", uselist=False, cascade="all, delete-orphan", lazy="raise"
    )
    quotes: Mapped[list["Quote"]] = relationship(
        back_populates="rfq", cascade="all, delete-orphan", lazy="raise", order_by="Quote.submitted_at"
    )
    activity_logs: Mapped[list["ActivityLog"]] = relationship(
        back_populates="rfq", cascade="all, delete-orphan", lazy="raise", order_by="ActivityLog.id"
    )


class RFQConfig(Base):
    __tablename__ = "rfq_configs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rfq_id: Mapped[str] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), unique=True)
    trigger_window_minutes: Mapped[int] = mapped_column(Integer)  # X
    extension_duration_minutes: Mapped[int] = mapped_column(Integer)  # Y
    trigger_type: Mapped[TriggerType] = mapped_column(Enum(TriggerType, native_enum=False, length=20))

    rfq: Mapped[RFQ] = relationship(back_populates="config")


class Quote(Base):
    __tablename__ = "quotes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    rfq_id: Mapped[str] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    carrier_name: Mapped[str] = mapped_column(String(255))
    freight_charges: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    origin_charges: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    destination_charges: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    transit_time_days: Mapped[int] = mapped_column(Integer)
    validity_date: Mapped[date] = mapped_column(Date)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    rfq: Mapped[RFQ] = relationship(back_populates="quotes")


class ActivityLog(Base):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rfq_id: Mapped[str] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[EventType] = mapped_column(Enum(EventType, native_enum=False, length=24))
    description: Mapped[str] = mapped_column(Text)
    previous_close_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    new_close_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    rfq: Mapped[RFQ] = relationship(back_populates="activity_logs")
