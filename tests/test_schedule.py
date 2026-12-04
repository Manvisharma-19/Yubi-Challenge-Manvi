from datetime import date

import pytest

from bondengine.bond import Bond, BondValidationError
from bondengine.calendar import BusinessDayConvention, HolidayCalendar, add_months
from bondengine.daycount import DayCount


def make(**kw):
    base = dict(bond_id="T", issue_date=date(2025, 2, 15), maturity_date=date(2030, 2, 15),
                coupon_rate=0.06, frequency=2, day_count=DayCount.THIRTY_360)
    base.update(kw)
    return Bond(**base)


def test_regular_schedule_counts_and_amounts():
    b = make()
    assert len(b.schedule) == 10
    assert b.schedule[0].accrual_start == date(2025, 2, 15)
    assert b.schedule[-1].accrual_end == date(2030, 2, 15)
    assert all(p.amount == pytest.approx(3.0, abs=1e-12) for p in b.schedule)


def test_periods_are_contiguous():
    b = make(issue_date=date(2024, 11, 3), maturity_date=date(2034, 5, 31), frequency=4)
    for a, c in zip(b.schedule, b.schedule[1:]):
        assert a.accrual_end == c.accrual_start


def test_end_of_month_rule_keeps_month_ends():
    b = make(issue_date=date(2024, 2, 29), maturity_date=date(2027, 8, 31), frequency=2)
    assert [p.accrual_end for p in b.schedule[:3]] == [date(2024, 8, 31), date(2025, 2, 28), date(2025, 8, 31)]


def test_no_day_drift_from_repeated_stepping():
    # Stepping one month at a time from Mar 30 would get stuck on the 28th after February
    b = make(issue_date=date(2025, 1, 30), maturity_date=date(2026, 3, 30), frequency=12)
    assert b.schedule[-1].accrual_end == date(2026, 3, 30)
    assert b.schedule[-2].accrual_end == date(2026, 2, 28)
    assert b.schedule[-3].accrual_end == date(2026, 1, 30)


def test_short_front_stub_keeps_regular_reference_period():
    b = make(issue_date=date(2026, 11, 2), maturity_date=date(2031, 6, 15), day_count=DayCount.ACT_ACT_ICMA)
    stub = b.schedule[0]
    assert stub.accrual_start == date(2026, 11, 2)
    assert stub.accrual_end == date(2026, 12, 15)
    assert stub.ref_start == date(2026, 6, 15)
    assert stub.amount == pytest.approx(3.0 * 43 / 183, abs=1e-12)


def test_payment_dates_roll_but_accrual_dates_do_not():
    cal = HolidayCalendar(frozenset({date(2027, 3, 1)}))
    b = make(issue_date=date(2026, 2, 28), maturity_date=date(2028, 2, 28), frequency=2,
             calendar=cal, business_day_convention=BusinessDayConvention.MODIFIED_FOLLOWING)
    # 2027-02-28 is a Sunday; Following would cross into March, so Modified Following goes back
    p = next(p for p in b.schedule if p.accrual_end == date(2027, 2, 28))
    assert p.payment_date == date(2027, 2, 26)


@pytest.mark.parametrize("d, conv, expected", [
    (date(2026, 12, 26), BusinessDayConvention.FOLLOWING, date(2026, 12, 28)),
    (date(2026, 12, 26), BusinessDayConvention.PRECEDING, date(2026, 12, 24)),
    (date(2026, 12, 26), BusinessDayConvention.UNADJUSTED, date(2026, 12, 26)),
    (date(2027, 1, 31), BusinessDayConvention.MODIFIED_FOLLOWING, date(2027, 1, 29)),
])
def test_business_day_adjustment(d, conv, expected):
    cal = HolidayCalendar(frozenset({date(2026, 12, 25)}))
    assert cal.adjust(d, conv) == expected


def test_add_months_clamps():
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2024, 3, 15), -15) == date(2022, 12, 15)


@pytest.mark.parametrize("kw", [
    dict(maturity_date=date(2024, 1, 1)),
    dict(frequency=3),
    dict(coupon_rate=7.5),          # percent instead of decimal
    dict(coupon_rate=-0.01),
    dict(face_value=0),
    dict(frequency=0),               # zero frequency with a coupon
    dict(coupon_rate=0.0),           # zero coupon with a frequency
])
def test_invalid_term_sheets_rejected(kw):
    with pytest.raises(BondValidationError):
        make(**kw)


def test_settlement_bounds():
    b = make()
    with pytest.raises(BondValidationError):
        b.check_settlement(date(2025, 2, 14))
    with pytest.raises(BondValidationError):
        b.check_settlement(date(2030, 2, 15))
