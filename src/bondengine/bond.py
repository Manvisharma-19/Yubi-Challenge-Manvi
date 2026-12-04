"""Bond term sheet and coupon schedule."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from functools import cached_property

from .calendar import (
    WEEKENDS_ONLY,
    BusinessDayConvention,
    HolidayCalendar,
    add_months,
    is_month_end,
)
from .daycount import DayCount, year_fraction

VALID_FREQUENCIES = (0, 1, 2, 4, 12)  # 0 = zero-coupon


class BondValidationError(ValueError):
    """Raised when a term sheet is internally inconsistent."""


@dataclass(frozen=True)
class CouponPeriod:
    accrual_start: date   # unadjusted; equals issue date for a front stub
    accrual_end: date     # unadjusted coupon date
    ref_start: date       # notional regular period (ICMA reference period)
    ref_end: date
    payment_date: date    # business-day adjusted
    amount: float         # coupon cash amount for the bond's face value


@dataclass(frozen=True)
class Bond:
    bond_id: str
    issue_date: date
    maturity_date: date
    coupon_rate: float            # annual, decimal (0.0725 = 7.25%)
    frequency: int                # coupons per year, 0 for zero-coupon
    day_count: DayCount
    face_value: float = 100.0
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    calendar: HolidayCalendar = field(default=WEEKENDS_ONLY, compare=False)
    zero_compounding: int = 2     # compounding used to quote yields on zero-coupon bonds

    def __post_init__(self) -> None:
        errors = []
        if not self.bond_id:
            errors.append("bond_id is empty")
        if self.maturity_date <= self.issue_date:
            errors.append("maturity_date must be after issue_date")
        if self.frequency not in VALID_FREQUENCIES:
            errors.append(f"frequency must be one of {VALID_FREQUENCIES}")
        if not (0.0 <= self.coupon_rate <= 1.0):
            errors.append("coupon_rate must be between 0 and 1 (decimal, not percent)")
        if self.frequency == 0 and self.coupon_rate != 0.0:
            errors.append("a zero-coupon bond (frequency 0) must have coupon_rate 0")
        if self.frequency > 0 and self.coupon_rate == 0.0:
            errors.append("coupon_rate 0 needs frequency 0 (zero-coupon)")
        if not (self.face_value > 0):
            errors.append("face_value must be positive")
        if self.zero_compounding not in (1, 2, 4, 12):
            errors.append("zero_compounding must be 1, 2, 4 or 12")
        if errors:
            raise BondValidationError(f"{self.bond_id or '<no id>'}: " + "; ".join(errors))

    @property
    def is_zero_coupon(self) -> bool:
        return self.frequency == 0

    @property
    def yield_frequency(self) -> int:
        return self.zero_compounding if self.is_zero_coupon else self.frequency

    @property
    def end_of_month(self) -> bool:
        return is_month_end(self.maturity_date)

    def year_fraction(self, d1: date, d2: date, ref_start: date, ref_end: date) -> float:
        return year_fraction(d1, d2, self.day_count, ref_start, ref_end, self.frequency)

    @cached_property
    def schedule(self) -> tuple[CouponPeriod, ...]:
        """Coupon periods, generated backwards from maturity.

        Dates are always computed as maturity minus k*step months (never by
        repeatedly stepping), so a 31st does not drift to the 28th. If the
        issue date is not on the regular grid, the first period is a short
        front stub that keeps the regular period as its ICMA reference.
        """
        if self.is_zero_coupon:
            return ()
        step = 12 // self.frequency
        eom = self.end_of_month
        coupon_dates = [self.maturity_date]
        k = 1
        while True:
            d = add_months(self.maturity_date, -step * k, eom)
            if d <= self.issue_date:
                quasi_start = d
                break
            coupon_dates.append(d)
            k += 1
        coupon_dates.reverse()

        periods = []
        prev_regular = quasi_start
        for i, end in enumerate(coupon_dates):
            start = self.issue_date if i == 0 else coupon_dates[i - 1]
            ref_start = prev_regular
            yf = self.year_fraction(start, end, ref_start, end)
            periods.append(
                CouponPeriod(
                    accrual_start=start,
                    accrual_end=end,
                    ref_start=ref_start,
                    ref_end=end,
                    payment_date=self.calendar.adjust(end, self.business_day_convention),
                    amount=self.face_value * self.coupon_rate * yf,
                )
            )
            prev_regular = end
        return tuple(periods)

    def current_period_index(self, settlement: date) -> int:
        """Index of the period with accrual_start <= settlement < accrual_end."""
        self.check_settlement(settlement)
        periods = self.schedule
        lo, hi = 0, len(periods) - 1
        while lo < hi:  # binary search: first period whose end is after settlement
            mid = (lo + hi) // 2
            if periods[mid].accrual_end <= settlement:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def check_settlement(self, settlement: date) -> None:
        if settlement < self.issue_date:
            raise BondValidationError(f"{self.bond_id}: settlement {settlement} is before issue")
        if settlement >= self.maturity_date:
            raise BondValidationError(
                f"{self.bond_id}: settlement {settlement} is on/after maturity, no cash flows remain"
            )
