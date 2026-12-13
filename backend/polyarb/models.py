from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    slug: Mapped[str] = mapped_column(String(512))
    title: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64), index=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    neg_risk: Mapped[bool] = mapped_column(Boolean, default=False)
    # Augmented neg-risk events can gain outcomes later, so "buy every Yes" is unsafe there.
    neg_risk_augmented: Mapped[bool] = mapped_column(Boolean, default=False)
    # Markets in the Gamma event that are still open, whether or not we track them.
    open_market_count: Mapped[int | None] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Market(Base):
    __tablename__ = "markets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # Gamma market id
    condition_id: Mapped[str | None] = mapped_column(String(80), index=True)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("events.id"), index=True)
    slug: Mapped[str] = mapped_column(String(512))
    question: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(64), index=True)
    image: Mapped[str | None] = mapped_column(Text)

    outcomes: Mapped[list] = mapped_column(JSON, default=list)
    asset_ids: Mapped[list] = mapped_column(JSON, default=list)  # trading ids, aligned with outcomes
    outcome_prices: Mapped[list] = mapped_column(JSON, default=list)
    best_bid: Mapped[float | None] = mapped_column(Float)
    best_ask: Mapped[float | None] = mapped_column(Float)
    last_trade_price: Mapped[float | None] = mapped_column(Float)
    price_change_24h: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float] = mapped_column(Float, default=0)
    volume_24h: Mapped[float] = mapped_column(Float, default=0)
    liquidity: Mapped[float] = mapped_column(Float, default=0)
    neg_risk: Mapped[bool] = mapped_column(Boolean, default=False)
    neg_risk_other: Mapped[bool] = mapped_column(Boolean, default=False)
    group_item_title: Mapped[str | None] = mapped_column(String(256))
    # Taker fee per share = fee_rate * (p * (1 - p)) ** fee_exponent.
    fee_rate: Mapped[float | None] = mapped_column(Float)
    fee_exponent: Mapped[float | None] = mapped_column(Float)
    tick_size: Mapped[float | None] = mapped_column(Float)
    min_order_size: Mapped[float | None] = mapped_column(Float)
    version: Mapped[str | None] = mapped_column(String(8))

    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)

    # active -> ended -> archived
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    resolved_outcome: Mapped[str | None] = mapped_column(String(128))

    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    update_count: Mapped[int] = mapped_column(Integer, default=0)
    history_backfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Denormalised by the opportunities finder for fast sorting.
    correlated_count: Mapped[int] = mapped_column(Integer, default=0, index=True)
    max_correlation: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (Index("ix_markets_status_category", "status", "category"),)


class PricePoint(Base):
    """Price of the first outcome (YES) of a market, one row per time bucket."""

    __tablename__ = "price_points"

    market_id: Mapped[str] = mapped_column(ForeignKey("markets.id", ondelete="CASCADE"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    price: Mapped[float] = mapped_column(Float)


class Correlation(Base):
    __tablename__ = "correlations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    market_a_id: Mapped[str] = mapped_column(ForeignKey("markets.id", ondelete="CASCADE"), index=True)
    market_b_id: Mapped[str] = mapped_column(ForeignKey("markets.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(64), index=True)
    semantic_score: Mapped[float] = mapped_column(Float)
    price_corr: Mapped[float | None] = mapped_column(Float)
    return_corr: Mapped[float | None] = mapped_column(Float)
    n_points: Mapped[int] = mapped_column(Integer, default=0)
    bucket_seconds: Mapped[int] = mapped_column(Integer, default=3600)
    aligned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    same_event: Mapped[bool] = mapped_column(Boolean, default=False)
    price_gap: Mapped[float | None] = mapped_column(Float)  # yes_a - yes_b at compute time
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("market_a_id", "market_b_id", name="uq_correlation_pair"),)


class ArbGroup(Base):
    """Linked legs placed from the side-by-side terminal; P&L is reported per group."""

    __tablename__ = "arb_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_a_id: Mapped[str] = mapped_column(ForeignKey("markets.id"))
    market_b_id: Mapped[str] = mapped_column(ForeignKey("markets.id"))
    status: Mapped[str] = mapped_column(String(16), default="open")
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TerminalOrder(Base):
    __tablename__ = "terminal_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    arb_group_id: Mapped[int | None] = mapped_column(ForeignKey("arb_groups.id"), index=True)
    market_id: Mapped[str] = mapped_column(ForeignKey("markets.id"), index=True)
    asset_id: Mapped[str] = mapped_column(String(100))
    outcome: Mapped[str] = mapped_column(String(128))
    side: Mapped[str] = mapped_column(String(4))  # BUY / SELL
    order_type: Mapped[str] = mapped_column(String(8))  # MARKET / LIMIT
    price: Mapped[float | None] = mapped_column(Float)  # limit price, or price cap for market orders
    size: Mapped[float | None] = mapped_column(Float)  # shares
    amount: Mapped[float | None] = mapped_column(Float)  # pUSD to spend (market buys)
    pm_order_id: Mapped[str | None] = mapped_column(String(100), index=True)
    status: Mapped[str] = mapped_column(String(24), default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    filled_size: Mapped[float] = mapped_column(Float, default=0)
    filled_cost: Mapped[float] = mapped_column(Float, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArbOpportunity(Base):
    """A set of legs whose worst-case payout exceeds their cost, found by the scanner."""

    __tablename__ = "arb_opportunities"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)  # kind + market ids, stable across scans
    kind: Mapped[str] = mapped_column(String(24), index=True)  # ladder / all_no / all_yes
    event_id: Mapped[str | None] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(64))
    basis: Mapped[str] = mapped_column(Text)  # why the worst case pays `payout`
    legs: Mapped[list] = mapped_column(JSON, default=list)
    payout: Mapped[float] = mapped_column(Float)  # worst-case payout per set, in $
    best_cost: Mapped[float] = mapped_column(Float)  # cost of one set at the best asks, fees included
    edge: Mapped[float] = mapped_column(Float)  # payout - best_cost
    size: Mapped[float] = mapped_column(Float)  # sets fillable while each extra set still profits
    cost: Mapped[float] = mapped_column(Float)  # total cost of `size` sets, fees included
    fees: Mapped[float] = mapped_column(Float)
    profit: Mapped[float] = mapped_column(Float)  # size * payout - cost
    min_order_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(8), default="live", index=True)  # live / gone
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    peak_profit: Mapped[float] = mapped_column(Float, default=0)


class BotState(Base):
    __tablename__ = "bot_state"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
