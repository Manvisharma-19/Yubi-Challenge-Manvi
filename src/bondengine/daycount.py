"""Day-count conventions.

A day-count convention turns two dates into a year fraction. It decides how
much interest accrues between those dates, so a wrong convention means a
wrong price even when every formula is right.
"""

from __future__ import annotations

import calendar
from datetime import date
from enum import Enum


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT-ISDA"
    ACT_ACT_ICMA = "ACT/ACT-ICMA"
    THIRTY_360 = "30/360"      # US / ISDA "Bond Basis"
    THIRTY_E_360 = "30E/360"   # Eurobond basis

    @classmethod
    def parse(cls, text: str) -> "DayCount":
        key = text.strip().upper().replace(" ", "")
        aliases = {
            "ACT/365": cls.ACT_365F,
            "ACT/365FIXED": cls.ACT_365F,
            "ACT/ACT": cls.ACT_ACT_ICMA,
            "ACTUAL/ACTUAL": cls.ACT_ACT_ICMA,
            "30/360US": cls.THIRTY_360,
            "BONDBASIS": cls.THIRTY_360,
            "30E/360ISMA": cls.THIRTY_E_360,
        }
        if key in aliases:
            return aliases[key]
        for member in cls:
            if member.value == key:
                return member
        raise ValueError(f"Unknown day-count convention: {text!r}")


def _thirty_360(d1: date, d2: date, european: bool) -> float:
    day1, day2 = d1.day, d2.day
    if european:
        day1 = min(day1, 30)
        day2 = min(day2, 30)
    else:
        if day1 == 31:
            day1 = 30
        if day2 == 31 and day1 == 30:
            day2 = 30
    days = 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (day2 - day1)
    return days / 360.0


def _act_act_isda(d1: date, d2: date) -> float:
    if d1 == d2:
        return 0.0
    total = 0.0
    start = d1
    while start.year < d2.year:
        year_end = date(start.year + 1, 1, 1)
        basis = 366.0 if calendar.isleap(start.year) else 365.0
        total += (year_end - start).days / basis
        start = year_end
    basis = 366.0 if calendar.isleap(start.year) else 365.0
    total += (d2 - start).days / basis
    return total


def year_fraction(
    d1: date,
    d2: date,
    convention: DayCount,
    ref_start: date | None = None,
    ref_end: date | None = None,
    frequency: int | None = None,
) -> float:
    """Year fraction between d1 and d2 (d1 <= d2).

    ACT/ACT-ICMA needs the coupon period that contains the dates
    (ref_start, ref_end) and the coupon frequency.
    """
    if d2 < d1:
        raise ValueError(f"year_fraction requires d1 <= d2, got {d1} > {d2}")
    if convention is DayCount.ACT_360:
        return (d2 - d1).days / 360.0
    if convention is DayCount.ACT_365F:
        return (d2 - d1).days / 365.0
    if convention is DayCount.ACT_ACT_ISDA:
        return _act_act_isda(d1, d2)
    if convention is DayCount.THIRTY_360:
        return _thirty_360(d1, d2, european=False)
    if convention is DayCount.THIRTY_E_360:
        return _thirty_360(d1, d2, european=True)
    if convention is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or not frequency:
            raise ValueError("ACT/ACT-ICMA needs ref_start, ref_end and frequency")
        period_days = (ref_end - ref_start).days
        if period_days <= 0:
            raise ValueError("ACT/ACT-ICMA reference period must be positive")
        return (d2 - d1).days / (frequency * period_days)
    raise ValueError(f"Unsupported convention {convention}")
