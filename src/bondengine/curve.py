"""Market data: a zero-coupon yield curve, curve pricing and Z-spread.

The curve holds continuously compounded zero rates at tenors (in years),
interpolated linearly in rate and extrapolated flat. Cash flows are timed
on their business-day adjusted payment dates, using ACT/365F from
settlement, the usual curve time convention.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from datetime import date

from .bond import Bond, BondValidationError
from .daycount import DayCount, year_fraction
from .pricing import accrued_interest


@dataclass(frozen=True)
class ZeroCurve:
    tenors: tuple[float, ...]
    rates: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.tenors) == 0 or len(self.tenors) != len(self.rates):
            raise ValueError("curve needs at least one point and equal-length tenors/rates")
        if any(t <= 0 for t in self.tenors):
            raise ValueError("curve tenors must be positive")
        if any(b <= a for a, b in zip(self.tenors, self.tenors[1:])):
            raise ValueError("curve tenors must be strictly increasing")
        if not all(math.isfinite(r) for r in self.rates):
            raise ValueError("curve rates must be finite")

    def zero_rate(self, t: float) -> float:
        if t <= self.tenors[0]:
            return self.rates[0]
        if t >= self.tenors[-1]:
            return self.rates[-1]
        i = bisect.bisect_right(self.tenors, t)
        t0, t1 = self.tenors[i - 1], self.tenors[i]
        r0, r1 = self.rates[i - 1], self.rates[i]
        return r0 + (r1 - r0) * (t - t0) / (t1 - t0)

    def discount(self, t: float, spread: float = 0.0) -> float:
        return math.exp(-(self.zero_rate(t) + spread) * t)


def _curve_cash_flows(bond: Bond, settlement: date) -> list[tuple[float, float]]:
    bond.check_settlement(settlement)
    if bond.is_zero_coupon:
        pay = bond.calendar.adjust(bond.maturity_date, bond.business_day_convention)
        return [(year_fraction(settlement, max(pay, settlement), DayCount.ACT_365F), bond.face_value)]
    idx = bond.current_period_index(settlement)
    flows = []
    periods = bond.schedule[idx:]
    for i, p in enumerate(periods):
        amount = p.amount + (bond.face_value if i == len(periods) - 1 else 0.0)
        t = year_fraction(settlement, max(p.payment_date, settlement), DayCount.ACT_365F)
        flows.append((t, amount))
    return flows


def dirty_price_from_curve(bond: Bond, settlement: date, curve: ZeroCurve, spread: float = 0.0) -> float:
    return math.fsum(cf * curve.discount(t, spread) for t, cf in _curve_cash_flows(bond, settlement))


def z_spread(bond: Bond, settlement: date, clean_price: float, curve: ZeroCurve) -> float:
    """Constant spread over the zero curve that reproduces the market price."""
    target = clean_price + accrued_interest(bond, settlement)
    if not (target > 0):
        raise BondValidationError(f"{bond.bond_id}: dirty price must be positive")
    flows = _curve_cash_flows(bond, settlement)

    def price(s: float) -> float:
        return math.fsum(cf * curve.discount(t, s) for t, cf in flows)

    lo, hi = -0.5, 0.5
    while price(lo) < target:
        lo *= 2
        if lo < -50:
            raise BondValidationError(f"{bond.bond_id}: no Z-spread reproduces price {clean_price}")
    while price(hi) > target:
        hi *= 2
        if hi > 50:
            raise BondValidationError(f"{bond.bond_id}: no Z-spread reproduces price {clean_price}")
    tol = 1e-12 * max(1.0, target)
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        p = price(mid)
        if abs(p - target) <= tol or hi - lo < 1e-15:
            return mid
        if p > target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
