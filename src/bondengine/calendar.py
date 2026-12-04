"""Business-day calendars and date-roll conventions.

Coupons that fall on a weekend or holiday are paid on a nearby business day.
Accrual uses the unadjusted dates; only payment dates are rolled.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


@dataclass(frozen=True)
class HolidayCalendar:
    """Weekends (Sat/Sun) plus an explicit set of holidays."""

    holidays: frozenset[date] = field(default_factory=frozenset)

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def adjust(self, d: date, convention: BusinessDayConvention) -> date:
        if convention is BusinessDayConvention.UNADJUSTED or self.is_business_day(d):
            return d
        if convention is BusinessDayConvention.PRECEDING:
            return self._roll(d, -1)
        rolled = self._roll(d, +1)
        if convention is BusinessDayConvention.MODIFIED_FOLLOWING and rolled.month != d.month:
            return self._roll(d, -1)
        return rolled

    def _roll(self, d: date, step: int) -> date:
        for _ in range(366):  # guard against a calendar with no business days
            d = d + timedelta(days=step)
            if self.is_business_day(d):
                return d
        raise ValueError("No business day found within one year")


WEEKENDS_ONLY = HolidayCalendar()


def is_month_end(d: date) -> bool:
    return d.day == _cal.monthrange(d.year, d.month)[1]


def add_months(d: date, months: int, end_of_month: bool = False) -> date:
    """Shift by whole months, clamping the day (Jan 31 + 1M -> Feb 28/29).

    With end_of_month=True a month-end date stays on month ends.
    """
    month_index = d.year * 12 + (d.month - 1) + months
    year, month = divmod(month_index, 12)
    month += 1
    last_day = _cal.monthrange(year, month)[1]
    day = last_day if end_of_month else min(d.day, last_day)
    return date(year, month, day)
