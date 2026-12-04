"""Property-based tests: thousands of random term sheets, the invariants must always hold.

Hypothesis generates bonds we never wrote by hand (odd dates, stubs, month
ends, leap years, extreme yields) and shrinks any failure to a minimal case.
"""

from datetime import date, timedelta

import pytest
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from bondengine.bond import Bond
from bondengine.daycount import DayCount
from bondengine.pricing import (
    accrued_interest, analytics, clean_price_from_yield, dirty_price_from_yield, yield_from_clean_price,
)

SETTINGS = settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@st.composite
def bond_and_settlement(draw):
    issue = draw(st.dates(min_value=date(1995, 1, 1), max_value=date(2035, 12, 31)))
    days = draw(st.integers(min_value=30, max_value=365 * 40))
    maturity = issue + timedelta(days=days)
    zero = draw(st.integers(min_value=0, max_value=9)) == 0  # ~10% zero-coupon
    frequency = 0 if zero else draw(st.sampled_from([1, 2, 4, 12]))
    coupon = 0.0 if zero else draw(st.floats(min_value=0.0001, max_value=0.25))
    b = Bond(
        bond_id="P", issue_date=issue, maturity_date=maturity, coupon_rate=coupon,
        frequency=frequency, day_count=draw(st.sampled_from(list(DayCount))),
        face_value=draw(st.sampled_from([100.0, 1000.0, 1_000_000.0])),
    )
    settle = issue + timedelta(days=draw(st.integers(min_value=0, max_value=days - 1)))
    return b, settle


yields = st.floats(min_value=-0.02, max_value=0.40)


@SETTINGS
@given(bond_and_settlement(), yields)
def test_dirty_equals_clean_plus_accrued(bs, y):
    b, s = bs
    assert dirty_price_from_yield(b, s, y) == pytest.approx(
        clean_price_from_yield(b, s, y) + accrued_interest(b, s), rel=1e-12, abs=1e-12)


@SETTINGS
@given(bond_and_settlement())
def test_accrued_is_between_zero_and_the_current_coupon(bs):
    b, s = bs
    ai = accrued_interest(b, s)
    if b.is_zero_coupon:
        assert ai == 0.0
        return
    current = b.schedule[b.current_period_index(s)]
    assert 0.0 <= ai <= current.amount * (1 + 1e-12)


@SETTINGS
@given(bond_and_settlement(), yields, st.floats(min_value=1e-4, max_value=0.05))
def test_price_strictly_decreases_as_yield_rises(bs, y, dy):
    b, s = bs
    assert dirty_price_from_yield(b, s, y + dy) < dirty_price_from_yield(b, s, y)


@SETTINGS
@given(bond_and_settlement(), st.floats(min_value=-0.01, max_value=0.30))
def test_yield_price_round_trip(bs, y):
    b, s = bs
    clean = clean_price_from_yield(b, s, y)
    assume(clean > 1e-6 * b.face_value)
    # e.g. 30/360 counts Dec 30 -> Dec 31 as zero days: price no longer depends on yield
    assume((b.maturity_date - s).days > 5)
    solved = yield_from_clean_price(b, s, clean)
    assert clean_price_from_yield(b, s, solved) == pytest.approx(clean, rel=1e-9, abs=1e-9)
    assert solved == pytest.approx(y, abs=1e-7)


@SETTINGS
@given(bond_and_settlement(), yields)
def test_risk_measures_are_sane(bs, y):
    b, s = bs
    a = analytics(b, s, y)
    # widest year-fraction any convention can give (ACT/360, plus 30/360 month-end quirks)
    years_left = ((b.maturity_date - s).days + 3) / 360.0
    assert a.dirty_price > 0
    assert a.dv01 >= 0 and a.convexity >= 0 and a.macaulay_duration >= 0
    # Macaulay duration is a weighted average of cash-flow times, so it can't exceed maturity
    assert a.macaulay_duration <= years_left + 1e-9
    if (b.maturity_date - s).days > 5:  # strictly positive unless the day-count sees zero time left
        assert a.dv01 > 0 and a.convexity > 0


@SETTINGS
@given(bond_and_settlement(), yields)
def test_pricing_is_deterministic(bs, y):
    b, s = bs
    assert dirty_price_from_yield(b, s, y) == dirty_price_from_yield(b, s, y)


@SETTINGS
@given(bond_and_settlement())
def test_schedule_is_contiguous_and_ends_at_maturity(bs):
    b, _ = bs
    if b.is_zero_coupon:
        return
    sched = b.schedule
    assert sched[0].accrual_start == b.issue_date
    assert sched[-1].accrual_end == b.maturity_date
    for p, q in zip(sched, sched[1:]):
        assert p.accrual_end == q.accrual_start
    assert all(p.accrual_start < p.accrual_end for p in sched)
