"""Rule-based arbitrage detection: no models, only logic between markets.

Three structures are checked:

- all_no:  markets in one neg-risk event can't both resolve Yes. Buying No on k of
           them pays at least (k - 1) dollars, whoever wins and even if a new
           outcome is added later.
- all_yes: in a neg-risk event whose outcome list is closed and fully tracked,
           exactly one market resolves Yes, so one Yes of each pays exactly $1.
- ladder:  "above $2.80" always wins when "above $3.00" does. Yes on the broader
           rung plus No on the narrower rung pays at least $1.

Every leg is bought at the asks (taker), so taker fees apply to each fill.
"""

import re
from dataclasses import dataclass, field

# --- fees ------------------------------------------------------------------


def taker_fee(price: float, rate: float | None, exponent: float | None) -> float:
    """Fee per share in $; Polymarket charges rate * p * (1 - p) (exponent 1)."""
    if not rate:
        return 0.0
    return rate * (price * (1.0 - price)) ** (exponent or 1.0)


# --- order-book walk -------------------------------------------------------


@dataclass
class Leg:
    market_id: str
    outcome: str  # "Yes" / "No"
    asset_id: str
    label: str
    question: str
    asks: list[tuple[float, float]]  # (price, size), cheapest first
    fee_rate: float | None
    fee_exponent: float | None
    min_order_size: float | None
    # Filled by walk():
    shares: float = 0.0
    spend: float = 0.0
    fees: float = 0.0


@dataclass
class Result:
    best_cost: float  # one set at the best asks, fees included
    size: float  # sets worth buying
    cost: float  # total spend for `size` sets, fees included
    fees: float
    profit: float
    legs: list[Leg] = field(default_factory=list)

    @property
    def edge(self) -> float:
        return self.profit / self.size if self.size else 0.0


def walk(legs: list[Leg], payout: float, max_sets: float | None = None) -> Result | None:
    """Buy sets (one share of every leg) level by level while each extra set profits.

    Returns None when a leg has no asks. `size` is 0 when even the first set loses.
    """
    if not legs or any(not leg.asks for leg in legs):
        return None
    best_cost = sum(leg.asks[0][0] + taker_fee(leg.asks[0][0], leg.fee_rate, leg.fee_exponent) for leg in legs)
    idx = [0] * len(legs)
    left = [leg.asks[0][1] for leg in legs]
    size = cost = fees = 0.0
    while True:
        unit = 0.0
        unit_fee = 0.0
        for leg, i in zip(legs, idx):
            p = leg.asks[i][0]
            f = taker_fee(p, leg.fee_rate, leg.fee_exponent)
            unit += p + f
            unit_fee += f
        if unit >= payout:
            break
        q = min(left)
        if max_sets is not None:
            q = min(q, max_sets - size)
        if q <= 0:
            break
        for k, leg in enumerate(legs):
            p = leg.asks[idx[k]][0]
            f = taker_fee(p, leg.fee_rate, leg.fee_exponent)
            leg.shares += q
            leg.spend += q * (p + f)
            leg.fees += q * f
            left[k] -= q
        size += q
        cost += q * unit
        fees += q * unit_fee
        exhausted = False
        for k, leg in enumerate(legs):
            if left[k] <= 1e-9:
                idx[k] += 1
                if idx[k] >= len(leg.asks):
                    exhausted = True
                    break
                left[k] = leg.asks[idx[k]][1]
        if exhausted:
            break
    return Result(best_cost=best_cost, size=size, cost=cost, fees=fees, profit=size * payout - cost, legs=legs)


# --- ladder parsing --------------------------------------------------------

_NUM = r"\$?\s*(?P<num>\d[\d,]*(?:\.\d+)?|\.\d+)\s*(?P<unit>k|m|b|bn|thousand|million|billion|trillion|%|¢)?(?![\w.])"
_UP = r"above|over|greater than|more than|higher than|at least|exceeds?|exceeding|reach(?:es)?|hits?|surpass(?:es)?|≥|>=|>"
_DOWN = r"below|under|less than|fewer than|lower than|at most|dips? to|falls? to|drops? to|≤|<=|<"
_PREFIX = re.compile(rf"\b(?P<cmp>{_UP}|{_DOWN})\s+(?P<mark>\((?:high|low)\)\s*)?(?:of\s+)?{_NUM}", re.I)
_POSTFIX = re.compile(rf"{_NUM}\s*(?P<cmp>\+|or more|or higher|or above|or greater|or less|or lower|or below|or fewer)", re.I)
_UP_SET = {"+", "or more", "or higher", "or above", "or greater"}
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "trillion": 1e12}
_RANGE = re.compile(r"\bbetween\b|\d\s*[-–]\s*\d", re.I)
# "hit"/"reach" questions can go either way ("Will gas hit $3.20 (Low)?"), so they
# only count when the question marks the direction.
_TOUCH = re.compile(r"reach(?:es)?|hits?|surpass(?:es)?", re.I)
_HIGH = re.compile(r"\(high\)|↑", re.I)
_LOW = re.compile(r"\(low\)|↓", re.I)


@dataclass(frozen=True)
class Threshold:
    template: str  # question with the threshold replaced by {N}
    direction: int  # +1: Yes when the value is above N; -1: below N
    value: float


def _value(raw: str, unit: str | None) -> float:
    v = float(raw.replace(",", ""))
    return v * _SCALE.get((unit or "").lower(), 1.0)


def parse_threshold(question: str) -> Threshold | None:
    """Find the single comparison in a question, e.g. "be above $3.00?" -> (+1, 3.0)."""
    q = " ".join(question.split())
    if _RANGE.search(q):
        return None
    pre = list(_PREFIX.finditer(q))
    post = list(_POSTFIX.finditer(q))
    if len(pre) + len(post) != 1:
        return None
    m = (pre or post)[0]
    cmp_word = m.group("cmp").lower()
    if pre:
        direction = -1 if re.fullmatch(_DOWN, cmp_word, re.I) else 1
        if _TOUCH.fullmatch(cmp_word):
            high, low = bool(_HIGH.search(q)), bool(_LOW.search(q))
            if high == low:
                return None
            direction = 1 if high else -1
        unit = (m.group("unit") or "").lower()
        mark = (m.group("mark") or "").strip().lower()
        token = f"{cmp_word} {mark + ' ' if mark else ''}{{N}}{unit}"
    else:
        direction = 1 if cmp_word in _UP_SET else -1
        unit = (m.group("unit") or "").lower()
        token = f"{{N}}{unit} {cmp_word}"
    value = _value(m.group("num"), unit if unit not in ("%", "¢") else None)
    template = (q[: m.start()] + token + q[m.end() :]).lower()
    return Threshold(template=template, direction=direction, value=value)


def ladder_pairs(markets: list[tuple[str, Threshold]]) -> list[tuple[str, str]]:
    """(broader_id, narrower_id) for every pair in one template group.

    For "above" questions the lower threshold is broader; for "below" the higher one.
    Pairs with equal thresholds are skipped.
    """
    out = []
    for i, (a_id, a) in enumerate(markets):
        for b_id, b in markets[i + 1 :]:
            if a.value == b.value or a.direction != b.direction:
                continue
            a_broader = (a.value < b.value) if a.direction > 0 else (a.value > b.value)
            out.append((a_id, b_id) if a_broader else (b_id, a_id))
    return out
