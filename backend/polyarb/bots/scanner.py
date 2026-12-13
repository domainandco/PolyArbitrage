"""Arbitrage scanner: finds sets of legs that pay more in the worst case than they cost.

1. Screen every active market with the top-of-book prices the updater keeps
   (a few minutes old at most), with some slack so near-misses are re-checked.
2. Fetch live order books from the CLOB only for the screened candidates.
3. Walk the books leg by leg, fees included, to size each opportunity.

See polyarb.arb for the logic behind each kind.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from ..arb import Leg, Result, ladder_pairs, parse_threshold, walk
from ..config import get_settings
from ..db import session_scope
from ..models import ArbOpportunity, Event, Market
from ..polymarket import clob
from .base import Bot, utcnow

log = logging.getLogger(__name__)


@dataclass
class Row:
    id: str
    question: str
    label: str
    event_id: str | None
    event_title: str
    category: str
    yes_asset: str
    no_asset: str
    best_bid: float | None
    best_ask: float | None
    fee_rate: float | None
    fee_exponent: float | None
    min_order_size: float | None
    end_date: object
    neg_risk: bool


@dataclass
class Candidate:
    kind: str
    key: str
    event_id: str | None
    title: str
    category: str
    basis: str
    payout: float
    legs: list[tuple[Row, str]]  # (market, "Yes" / "No")
    end_date: object
    subset: bool = False  # all_no: may drop legs that only add cost


def _binary(m: Market) -> tuple[str, str] | None:
    outs = [str(o).strip().lower() for o in (m.outcomes or [])]
    if outs != ["yes", "no"] or len(m.asset_ids or []) != 2:
        return None
    return str(m.asset_ids[0]), str(m.asset_ids[1])


def _max_end(rows: list[Row]):
    ends = [r.end_date for r in rows if r.end_date]
    return max(ends) if ends else None


class ScannerBot(Bot):
    name = "scanner"

    def __init__(self) -> None:
        super().__init__()
        self.settings = get_settings()
        self.interval = self.settings.scanner_interval_s

    # --- load & screen ---------------------------------------------------

    async def load(self) -> tuple[list[Row], dict[str, Event]]:
        async with session_scope() as session:
            markets = (await session.execute(select(Market).where(Market.status == "active"))).scalars().all()
            events = {e.id: e for e in (await session.execute(select(Event))).scalars()}
        rows = []
        for m in markets:
            ids = _binary(m)
            if not ids:
                continue
            ev = events.get(m.event_id or "")
            rows.append(
                Row(
                    id=m.id,
                    question=m.question,
                    label=m.group_item_title or m.question,
                    event_id=m.event_id,
                    event_title=ev.title if ev else m.question,
                    category=m.category,
                    yes_asset=ids[0],
                    no_asset=ids[1],
                    best_bid=m.best_bid,
                    best_ask=m.best_ask,
                    fee_rate=m.fee_rate,
                    fee_exponent=m.fee_exponent,
                    min_order_size=m.min_order_size,
                    end_date=m.end_date,
                    neg_risk=bool(m.neg_risk),
                )
            )
        return rows, events

    def screen(self, rows: list[Row], events: dict[str, Event]) -> list[Candidate]:
        slack = self.settings.arb_screen_slack
        out: list[Candidate] = []

        by_event: dict[str, list[Row]] = defaultdict(list)
        for r in rows:
            if r.event_id:
                by_event[r.event_id].append(r)

        # Neg-risk events: at most one market resolves Yes.
        for eid, ms in by_event.items():
            ev = events.get(eid)
            if not ev or not ev.neg_risk or len(ms) < 2 or not all(m.neg_risk for m in ms):
                continue
            bids = [m for m in ms if m.best_bid and m.best_bid > 0]
            if len(bids) >= 2 and sum(m.best_bid for m in bids) > 1 - slack:
                out.append(
                    Candidate(
                        kind="all_no",
                        key=f"all_no:{eid}",
                        event_id=eid,
                        title=ev.title,
                        category=ev.category,
                        basis="At most one market in this event can resolve Yes, so No on k of them pays at least k − 1 dollars.",
                        payout=0.0,  # set per subset
                        legs=[(m, "No") for m in bids],
                        end_date=_max_end(bids),
                        subset=True,
                    )
                )
            complete = not ev.neg_risk_augmented and ev.open_market_count == len(ms)
            asks = [m.best_ask for m in ms]
            if complete and all(a and a > 0 for a in asks) and sum(asks) < 1 + slack:
                out.append(
                    Candidate(
                        kind="all_yes",
                        key=f"all_yes:{eid}",
                        event_id=eid,
                        title=ev.title,
                        category=ev.category,
                        basis=f"Exactly one of these {len(ms)} markets resolves Yes, so one Yes share of each pays $1.",
                        payout=1.0,
                        legs=[(m, "Yes") for m in ms],
                        end_date=_max_end(ms),
                    )
                )

        # Threshold ladders: same question apart from the number, same end date.
        groups: dict[tuple, list[tuple[str, object]]] = defaultdict(list)
        by_id = {r.id: r for r in rows}
        for r in rows:
            t = parse_threshold(r.question)
            if t:
                day = r.end_date.date() if r.end_date else None
                groups[(t.template, t.direction, day)].append((r.id, t))
        for members in groups.values():
            if len(members) < 2:
                continue
            for broad_id, narrow_id in ladder_pairs(members):
                b, n = by_id[broad_id], by_id[narrow_id]
                if not b.best_ask or n.best_bid is None:
                    continue
                # Yes on the broader rung + No on the narrower one (No ask = 1 - Yes bid).
                if b.best_ask + (1 - n.best_bid) < 1 + slack:
                    out.append(
                        Candidate(
                            kind="ladder",
                            key=f"ladder:{b.id}:{n.id}",
                            event_id=b.event_id,
                            title=b.event_title,
                            category=b.category,
                            basis=(
                                f"“{b.label}” always resolves Yes when “{n.label}” does, so Yes on the first "
                                "plus No on the second pays at least $1."
                            ),
                            payout=1.0,
                            legs=[(b, "Yes"), (n, "No")],
                            end_date=_max_end([b, n]),
                        )
                    )
        return out

    # --- price with live books -------------------------------------------

    async def books(self, asset_ids: list[str]) -> dict[str, list[tuple[float, float]]]:
        out: dict[str, list[tuple[float, float]]] = {}
        for i in range(0, len(asset_ids), 100):
            for b in await clob.order_books(asset_ids[i : i + 100]):
                asks = sorted(((float(x["price"]), float(x["size"])) for x in b.get("asks", [])), key=lambda x: x[0])
                out[str(b.get("asset_id"))] = [a for a in asks if a[1] > 0]
        return out

    def _legs(self, c: Candidate, books: dict) -> list[Leg]:
        default_rate = self.settings.arb_default_fee_rate
        legs = []
        for m, side in c.legs:
            asset = m.yes_asset if side == "Yes" else m.no_asset
            legs.append(
                Leg(
                    market_id=m.id,
                    outcome=side,
                    asset_id=asset,
                    label=m.label,
                    question=m.question,
                    asks=books.get(asset, []),
                    fee_rate=m.fee_rate if m.fee_rate is not None else default_rate,
                    fee_exponent=m.fee_exponent,
                    min_order_size=m.min_order_size,
                )
            )
        return legs

    def evaluate(self, c: Candidate, books: dict) -> tuple[Result, float] | None:
        legs = [leg for leg in self._legs(c, books) if leg.asks]
        if not c.subset:
            if len(legs) != len(c.legs):
                return None
            r = walk(legs, c.payout)
            return (r, c.payout) if r else None
        # all_no: keep the legs whose No is cheapest (largest 1 - ask), try every prefix.
        legs.sort(key=lambda leg: leg.asks[0][0])
        best: tuple[Result, float] | None = None
        for k in range(2, len(legs) + 1):
            trial = [
                Leg(**{f: getattr(x, f) for f in ("market_id", "outcome", "asset_id", "label", "question", "asks", "fee_rate", "fee_exponent", "min_order_size")})
                for x in legs[:k]
            ]
            r = walk(trial, float(k - 1))
            if r and (best is None or r.profit > best[0].profit):
                best = (r, float(k - 1))
        return best

    # --- run -------------------------------------------------------------

    async def run_once(self) -> None:
        s = self.settings
        rows, events = await self.load()
        cands = self.screen(rows, events)
        assets = sorted({(m.yes_asset if side == "Yes" else m.no_asset) for c in cands for m, side in c.legs})
        books = await self.books(assets) if assets else {}

        now = utcnow()
        found: dict[str, dict] = {}
        for c in cands:
            res = self.evaluate(c, books)
            if not res:
                continue
            r, payout = res
            if r.size <= 0 or r.profit < s.arb_min_profit_usd:
                continue
            min_size = max((leg.min_order_size or 0) for leg in r.legs)
            legs_json = [
                {
                    "market_id": leg.market_id,
                    "question": leg.question,
                    "label": leg.label,
                    "outcome": leg.outcome,
                    "asset_id": leg.asset_id,
                    "best_ask": leg.asks[0][0],
                    "avg_price": (leg.spend - leg.fees) / leg.shares if leg.shares else None,
                    "max_price": _max_price(leg),
                    "shares": leg.shares,
                    "spend": leg.spend,
                    "fees": leg.fees,
                    "fee_rate": leg.fee_rate,
                }
                for leg in r.legs
            ]
            found[c.key] = {
                "key": c.key,
                "kind": c.kind,
                "event_id": c.event_id,
                "title": c.title,
                "category": c.category,
                "basis": c.basis if c.kind != "all_no" else f"At most one of these {len(r.legs)} markets can resolve Yes, so one No share of each pays at least ${payout:.0f}.",
                "legs": legs_json,
                "payout": payout,
                "best_cost": r.best_cost,
                "edge": payout - r.best_cost,
                "size": r.size,
                "cost": r.cost,
                "fees": r.fees,
                "profit": r.profit,
                "min_order_ok": r.size >= min_size,
                "end_date": c.end_date,
                "status": "live",
                "first_seen_at": now,
                "last_seen_at": now,
                "peak_profit": r.profit,
            }

        async with session_scope() as session:
            if found:
                rows_ = list(found.values())
                stmt = insert(ArbOpportunity).values(rows_)
                set_ = {k: stmt.excluded[k] for k in rows_[0] if k not in ("key", "first_seen_at", "peak_profit")}
                # A row that went away and came back starts a new sighting.
                set_["first_seen_at"] = case(
                    (ArbOpportunity.status == "gone", stmt.excluded.first_seen_at), else_=ArbOpportunity.first_seen_at
                )
                set_["peak_profit"] = case(
                    (ArbOpportunity.status == "gone", stmt.excluded.peak_profit),
                    else_=func.greatest(ArbOpportunity.peak_profit, stmt.excluded.peak_profit),
                )
                await session.execute(stmt.on_conflict_do_update(index_elements=["key"], set_=set_))
            gone = update(ArbOpportunity).where(ArbOpportunity.status == "live")
            if found:
                gone = gone.where(ArbOpportunity.key.not_in(list(found)))
            await session.execute(gone.values(status="gone"))
            await session.execute(
                delete(ArbOpportunity).where(
                    ArbOpportunity.status == "gone", ArbOpportunity.last_seen_at < now - timedelta(days=s.arb_keep_gone_days)
                )
            )

        kinds = defaultdict(int)
        for f in found.values():
            kinds[f["kind"]] += 1
        self.stats.update(
            {
                "candidates": len(cands),
                "books": len(assets),
                "live": len(found),
                "live_by_kind": dict(kinds),
                "live_profit": round(sum(f["profit"] for f in found.values()), 2),
            }
        )
        log.info("scanner: %d candidates, %d books, %d live (%s)", len(cands), len(assets), len(found), dict(kinds))


def _max_price(leg: Leg) -> float | None:
    """Worst price paid on this leg: the limit price that fills `shares`."""
    if not leg.shares:
        return None
    need = leg.shares
    for p, q in leg.asks:
        need -= q
        if need <= 1e-9:
            return p
    return leg.asks[-1][0]
