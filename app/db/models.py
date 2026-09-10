"""SQLAlchemy models for PostgreSQL persistence."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Scan(Base):
    __tablename__ = "scans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    universes: Mapped[list] = mapped_column(ARRAY(Text))
    strategies: Mapped[list] = mapped_column(ARRAY(Text))
    regime: Mapped[str | None] = mapped_column(String(32))
    universe_size: Mapped[int] = mapped_column(Integer)
    scored_count: Mapped[int] = mapped_column(Integer)
    excluded_count: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(32), default="done")
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSONB, nullable=True)


class ScanResult(Base):
    __tablename__ = "scan_results"

    scan_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    rank: Mapped[int] = mapped_column(Integer)
    composite_score: Mapped[float] = mapped_column(Numeric(8, 2))
    fund_score: Mapped[float] = mapped_column(Numeric(8, 2))
    tech_score: Mapped[float] = mapped_column(Numeric(8, 2))
    sent_score: Mapped[float] = mapped_column(Numeric(8, 2))
    payload: Mapped[dict] = mapped_column(JSONB)


class SymbolCacheMeta(Base):
    __tablename__ = "symbol_cache_meta"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(32), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ttl_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    path: Mapped[str] = mapped_column(Text)


class FundamentalsHistory(Base):
    __tablename__ = "fundamentals_history"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    period_end: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    revenue: Mapped[float | None] = mapped_column(Numeric(18, 2))
    pat: Mapped[float | None] = mapped_column(Numeric(18, 2))
    ocf: Mapped[float | None] = mapped_column(Numeric(18, 2))
    source: Mapped[str] = mapped_column(String(32), default="screener")
