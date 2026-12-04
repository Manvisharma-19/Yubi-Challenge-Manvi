"""Yield-based pricing, yield solving and risk analytics.

Conventions
-----------
* Prices are per the bond's face value (use face_value=100 for "% of par").
* Yields are annual, compounded at the coupon frequency (street convention).
* Dirty price = sum of CF_i / (1 + y/f) ** t_i, where t_i is measured in coupon
  periods from settlement: t_i = w + i, and w is the remaining fraction of
  the current period under the bond's day-count.
* Clean price = dirty price - accrued interest.

Determinism: cash flows are always summed in date order with math.fsum
(exactly rounded summation), so results do not depend on summation order
or on how a batch is split across worker processes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

from .bond import Bond, BondValidationError
from .daycount import DayCount, year_fraction

PRICE_TOL = 1e-12
MAX_NEWTON_ITER = 50
MAX_BISECTION_ITER = 300
MAX_YIELD = 100.0  # 10,000%: anything above is treated as a bad quote


@dataclass(frozen=True)
class Analytics:
    bond_id: str
    settlement: date
    yield_to_maturity: float
    dirty_price: float
    clean_price: float
    accrued_interest: float
    macaulay_duration: float   # years
    modified_duration: float   # years
    convexity: float           # years^2
    dv01: float                # price change for a 1bp fall in yield, per face value


def accrued_interest(bond: Bond, settlement: date) -> float:
    bond.check_settlement(settlement)
    if bond.is_zero_coupon:
        return 0.0
    p = bond.schedule[bond.current_period_index(settlement)]
    yf = bond.year_fraction(p.accrual_start, settlement, p.ref_start, p.ref_end)
    return bond.face_value * bond.coupon_rate * yf


def _cash_flow_times(bond: Bond, settlement: date) -> tuple[list[float], list[float]]:
    """Remaining cash flows and their times in coupon periods from settlement."""
    bond.check_settlement(settlement)
    if bond.is_zero_coupon:
        convention = bond.day_count
        if convention is DayCount.ACT_ACT_ICMA:  # ICMA needs coupon periods; none exist
            convention = DayCount.ACT_ACT_ISDA
        years = year_fraction(settlement, bond.maturity_date, convention)
        return [bond.face_value], [years * bond.zero_compounding]

    idx = bond.current_period_index(settlement)
    periods = bond.schedule
    cur = periods[idx]
    w = bond.year_fraction(settlement, cur.accrual_end, cur.ref_start, cur.ref_end) / \
        bond.year_fraction(cur.ref_start, cur.ref_end, cur.ref_start, cur.ref_end)
    amounts, times = [], []
    for i, p in enumerate(periods[idx:]):
        amounts.append(p.amount)
        times.append(w + i)
    amounts[-1] += bond.face_value
    return amounts, times


def _check_yield(y: float, f: int) -> None:
    if not math.isfinite(y):
        raise ValueError(f"yield must be finite, got {y}")
    if y <= -f:
        raise ValueError(f"yield {y} gives a non-positive discount base (needs y > {-f})")


def _price_and_derivatives(amounts, times, y: float, f: int) -> tuple[float, float, float]:
    """Dirty price, dP/dy and d2P/dy2."""
    _check_yield(y, f)
    base = 1.0 + y / f
    pv, d1, d2 = [], [], []
    for cf, t in zip(amounts, times):
        disc = base ** (-t)
        pv.append(cf * disc)
        d1.append(-cf * t / f * disc / base)
        d2.append(cf * t * (t + 1) / (f * f) * disc / (base * base))
    return math.fsum(pv), math.fsum(d1), math.fsum(d2)


def dirty_price_from_yield(bond: Bond, settlement: date, y: float) -> float:
    amounts, times = _cash_flow_times(bond, settlement)
    return _price_and_derivatives(amounts, times, y, bond.yield_frequency)[0]


def clean_price_from_yield(bond: Bond, settlement: date, y: float) -> float:
    return dirty_price_from_yield(bond, settlement, y) - accrued_interest(bond, settlement)


def yield_from_clean_price(bond: Bond, settlement: date, clean_price: float) -> float:
    """Solve for the yield that reproduces a clean price.

    The price is strictly decreasing in yield (all cash flows are positive),
    so the root is unique. Newton's method is tried first because it
    converges in a few steps; if it leaves the valid domain or stalls, a
    bracketed bisection takes over, which always converges.
    """
    if not math.isfinite(clean_price):
        raise ValueError("clean price must be finite")
    if clean_price <= 0:
        raise BondValidationError(f"{bond.bond_id}: clean price {clean_price} must be positive")
    target = clean_price + accrued_interest(bond, settlement)
    amounts, times = _cash_flow_times(bond, settlement)
    if all(t <= 0.0 for t in times):
        raise BondValidationError(
            f"{bond.bond_id}: no time left to the final cash flow under {bond.day_count.value}; "
            "the price does not depend on yield, so yield is undefined"
        )
    f = bond.yield_frequency
    tol = PRICE_TOL * max(1.0, target)

    y = bond.coupon_rate if bond.coupon_rate > 0 else 0.05
    for _ in range(MAX_NEWTON_ITER):
        price, dp, _ = _price_and_derivatives(amounts, times, y, f)
        diff = price - target
        if abs(diff) <= tol:
            return y
        if dp == 0 or not math.isfinite(dp):
            break
        y_next = y - diff / dp
        if not math.isfinite(y_next) or y_next > MAX_YIELD:
            break
        if y_next <= -f:
            # On a convex price curve Newton can overshoot below the domain
            # limit y = -f. Step halfway towards the limit instead.
            y_next = 0.5 * (y - f)
        y = y_next

    return _bisect_yield(amounts, times, target, f, tol, bond.bond_id)


def _safe_price(amounts, times, y: float, f: int) -> float:
    """Price, or +inf when y is so close to -f that the discount factor overflows."""
    try:
        return _price_and_derivatives(amounts, times, y, f)[0]
    except OverflowError:
        return math.inf


def _bisect_yield(amounts, times, target, f, tol, bond_id) -> float:
    lo, hi = 0.0, 1.0
    while _safe_price(amounts, times, lo, f) < target:  # move lo down towards -f
        lo = 0.5 * (lo - f)
        if lo + f < 1e-12:
            raise BondValidationError(f"{bond_id}: price {target} is above the maximum attainable price")
    while _safe_price(amounts, times, hi, f) > target:  # move hi up
        hi *= 2
        if hi > MAX_YIELD:
            raise BondValidationError(f"{bond_id}: price {target} implies yield above {MAX_YIELD}")
    for _ in range(MAX_BISECTION_ITER):
        mid = 0.5 * (lo + hi)
        price = _safe_price(amounts, times, mid, f)
        if abs(price - target) <= tol or (hi - lo) < 1e-15:
            return mid
        if price > target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def analytics(bond: Bond, settlement: date, y: float) -> Analytics:
    amounts, times = _cash_flow_times(bond, settlement)
    f = bond.yield_frequency
    dirty, dp, d2p = _price_and_derivatives(amounts, times, y, f)
    base = 1.0 + y / f
    weighted = math.fsum(cf * (t / f) * base ** (-t) for cf, t in zip(amounts, times))
    accrued = accrued_interest(bond, settlement)
    return Analytics(
        bond_id=bond.bond_id,
        settlement=settlement,
        yield_to_maturity=y,
        dirty_price=dirty,
        clean_price=dirty - accrued,
        accrued_interest=accrued,
        macaulay_duration=weighted / dirty,
        modified_duration=-dp / dirty + 0.0,   # + 0.0 turns -0.0 into 0.0
        convexity=d2p / dirty,
        dv01=-dp * 1e-4 + 0.0,
    )
