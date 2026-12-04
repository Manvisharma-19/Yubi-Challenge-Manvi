from datetime import date

import pytest

from bondengine.daycount import DayCount, year_fraction


@pytest.mark.parametrize(
    "d1, d2, conv, expected",
    [
        # 30/360 Bond Basis: 31st -> 30th; d2=31 only rolled when d1 is 30/31
        (date(2020, 1, 31), date(2020, 3, 31), DayCount.THIRTY_360, 60 / 360),
        (date(2020, 1, 15), date(2020, 3, 31), DayCount.THIRTY_360, 76 / 360),
        # 30E/360: both ends capped at 30
        (date(2020, 1, 15), date(2020, 3, 31), DayCount.THIRTY_E_360, 75 / 360),
        (date(2020, 2, 29), date(2020, 8, 31), DayCount.THIRTY_E_360, 181 / 360),
        (date(2021, 1, 1), date(2021, 7, 1), DayCount.ACT_360, 181 / 360),
        (date(2021, 1, 1), date(2021, 7, 1), DayCount.ACT_365F, 181 / 365),
        # ISDA 2006 worked example: 61/365 + 121/366
        (date(2003, 11, 1), date(2004, 5, 1), DayCount.ACT_ACT_ISDA, 61 / 365 + 121 / 366),
        (date(2024, 1, 1), date(2025, 1, 1), DayCount.ACT_ACT_ISDA, 1.0),
    ],
)
def test_known_values(d1, d2, conv, expected):
    assert year_fraction(d1, d2, conv) == pytest.approx(expected, abs=1e-15)


def test_icma_full_regular_period_is_exactly_one_over_frequency():
    # 181 vs 184 actual days: ICMA still gives exactly 0.5 for each semiannual period
    for start, end in [(date(2025, 2, 15), date(2025, 8, 15)), (date(2025, 8, 15), date(2026, 2, 15))]:
        assert year_fraction(start, end, DayCount.ACT_ACT_ICMA, start, end, 2) == 0.5


def test_icma_requires_reference_period():
    with pytest.raises(ValueError):
        year_fraction(date(2025, 1, 1), date(2025, 2, 1), DayCount.ACT_ACT_ICMA)


def test_reversed_dates_rejected():
    with pytest.raises(ValueError):
        year_fraction(date(2025, 2, 1), date(2025, 1, 1), DayCount.ACT_360)


@pytest.mark.parametrize("text, conv", [("act/365", DayCount.ACT_365F), ("30/360 US", DayCount.THIRTY_360),
                                        ("ACT/ACT", DayCount.ACT_ACT_ICMA), ("30E/360", DayCount.THIRTY_E_360)])
def test_parse_aliases(text, conv):
    assert DayCount.parse(text) is conv


def test_parse_unknown():
    with pytest.raises(ValueError):
        DayCount.parse("ACT/999")
