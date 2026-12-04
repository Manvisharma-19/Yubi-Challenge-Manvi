"""Pricing against independent closed-form oracles, plus core invariants."""

from datetime import date

import pytest

from bondengine.bond import Bond, BondValidationError
from bondengine.daycount import DayCount
from bondengine.pricing import (
    accrued_interest, analytics, clean_price_from_yield, dirty_price_from_yield, yield_from_clean_price,
)


def bond(**kw):
    base = dict(bond_id="T", issue_date=date(2025, 2, 15), maturity_date=date(2035, 2, 15),
                coupon_rate=0.05, frequency=2, day_count=DayCount.THIRTY_360)
    base.update(kw)
    return Bond(**base)


def annuity_price(c, y, f, n, face=100.0):
    """Textbook closed form on a coupon date: coupon annuity + discounted redemption."""
    r = y / f
    return face * (c / f) * (1 - (1 + r) ** -n) / r + face * (1 + r) ** -n


@pytest.mark.parametrize("y", [0.01, 0.05, 0.0725, 0.12])
def test_matches_closed_form_on_coupon_date(y):
    b = bond()
    assert dirty_price_from_yield(b, date(2025, 2, 15), y) == pytest.approx(annuity_price(0.05, y, 2, 20), abs=1e-10)


def test_par_bond_prices_at_par_on_coupon_date():
    b = bond(coupon_rate=0.0718)
    assert clean_price_from_yield(b, date(2027, 8, 15), 0.0718) == pytest.approx(100.0, abs=1e-10)


def test_textbook_value_6pct_yield():
    # 10y 5% semiannual bond at 6% yield: 92.5613 (standard textbook figure)
    assert clean_price_from_yield(bond(), date(2025, 2, 15), 0.06) == pytest.approx(92.5613, abs=1e-4)


def test_zero_coupon_closed_form():
    z = bond(coupon_rate=0.0, frequency=0, day_count=DayCount.ACT_365F,
             issue_date=date(2026, 1, 1), maturity_date=date(2027, 1, 1))
    t = 365 / 365 * 2
    assert dirty_price_from_yield(z, date(2026, 1, 1), 0.06) == pytest.approx(100 / 1.03 ** t, abs=1e-12)
    assert accrued_interest(z, date(2026, 6, 1)) == 0.0


def test_accrued_interest_30_360():
    # Aug 14 -> Dec 7 under 30/360 is 113 days
    b = bond(issue_date=date(2023, 8, 14), maturity_date=date(2033, 8, 14), coupon_rate=0.0718)
    assert accrued_interest(b, date(2026, 12, 7)) == pytest.approx(100 * 0.0718 * 113 / 360, abs=1e-12)


def test_accrued_zero_on_coupon_date_and_coupon_excluded():
    b = bond()
    s = date(2026, 8, 15)
    assert accrued_interest(b, s) == 0.0
    # A coupon paid on the settlement date belongs to the seller, not in the price
    assert clean_price_from_yield(b, s, 0.05) == pytest.approx(100.0, abs=1e-10)


def test_dirty_equals_clean_plus_accrued_mid_period():
    b = bond(day_count=DayCount.ACT_ACT_ICMA)
    s = date(2026, 11, 3)
    assert dirty_price_from_yield(b, s, 0.061) == pytest.approx(
        clean_price_from_yield(b, s, 0.061) + accrued_interest(b, s), abs=1e-12)


def test_dirty_price_continuous_across_coupon_date():
    # Just before a coupon: dirty includes the coupon. Just after: it is gone, so dirty drops by ~coupon.
    b = bond()
    before = dirty_price_from_yield(b, date(2026, 8, 14), 0.05)
    after = dirty_price_from_yield(b, date(2026, 8, 15), 0.05)
    assert before - after == pytest.approx(2.5, abs=0.05)


@pytest.mark.parametrize("clean", [55.0, 92.5, 100.0, 118.25, 150.0])
def test_yield_round_trip(clean):
    b = bond(day_count=DayCount.ACT_365F, frequency=4)
    s = date(2027, 3, 9)
    y = yield_from_clean_price(b, s, clean)
    assert clean_price_from_yield(b, s, y) == pytest.approx(clean, abs=1e-9)


def test_negative_yield_supported():
    b = bond(coupon_rate=0.001, frequency=1, day_count=DayCount.ACT_ACT_ISDA)
    s = date(2026, 5, 5)
    y = yield_from_clean_price(b, s, 103.0)
    assert y < 0
    assert clean_price_from_yield(b, s, y) == pytest.approx(103.0, abs=1e-9)


def test_extreme_prices_fall_back_to_bisection_and_still_converge():
    b = bond()
    for clean in (2.0, 400.0):
        y = yield_from_clean_price(b, date(2025, 6, 1), clean)
        assert clean_price_from_yield(b, date(2025, 6, 1), y) == pytest.approx(clean, rel=1e-10)


def test_invalid_prices_and_yields_rejected():
    b = bond()
    with pytest.raises(BondValidationError):
        yield_from_clean_price(b, date(2025, 6, 1), -10.0)
    with pytest.raises(BondValidationError):
        yield_from_clean_price(b, date(2025, 6, 1), -1.0)   # dirty > 0 but clean < 0: still a bad quote
    with pytest.raises(ValueError):
        dirty_price_from_yield(b, date(2025, 6, 1), -2.5)   # 1 + y/2 <= 0
    with pytest.raises(ValueError):
        dirty_price_from_yield(b, date(2025, 6, 1), float("nan"))


def test_analytic_risk_matches_finite_differences():
    b = bond(maturity_date=date(2045, 2, 15))
    s, y, h = date(2026, 4, 20), 0.067, 1e-5
    a = analytics(b, s, y)
    up, dn = dirty_price_from_yield(b, s, y + h), dirty_price_from_yield(b, s, y - h)
    fd_mod = -(up - dn) / (2 * h) / a.dirty_price
    fd_conv = (up - 2 * a.dirty_price + dn) / (h * h) / a.dirty_price
    assert a.modified_duration == pytest.approx(fd_mod, rel=1e-7)
    assert a.convexity == pytest.approx(fd_conv, rel=1e-4)
    assert a.modified_duration == pytest.approx(a.macaulay_duration / (1 + y / 2), rel=1e-12)
    assert a.dv01 == pytest.approx(a.modified_duration * a.dirty_price * 1e-4, rel=1e-12)


def test_zero_coupon_macaulay_duration_equals_maturity():
    z = bond(coupon_rate=0.0, frequency=0, day_count=DayCount.ACT_365F,
             issue_date=date(2026, 1, 1), maturity_date=date(2031, 1, 1))
    a = analytics(z, date(2026, 1, 1), 0.07)
    assert a.macaulay_duration == pytest.approx(1826 / 365, abs=1e-12)


def test_yield_undefined_when_no_time_remains_under_day_count():
    # 30/360 counts Dec 30 -> Dec 31 as 0 days: price is face value for any yield
    z = bond(coupon_rate=0.0, frequency=0, issue_date=date(2030, 1, 1), maturity_date=date(2037, 12, 31))
    with pytest.raises(BondValidationError, match="yield is undefined"):
        yield_from_clean_price(z, date(2037, 12, 30), 100.0)


def test_newton_overshoot_below_domain_is_recovered():
    # Deep-premium long bond at ~0% yield: the first Newton step lands below y = -f
    b = bond(coupon_rate=0.25, frequency=1, day_count=DayCount.ACT_360,
             issue_date=date(2000, 1, 1), maturity_date=date(2034, 4, 2))
    s = date(2000, 1, 1)
    clean = clean_price_from_yield(b, s, 0.0)
    assert yield_from_clean_price(b, s, clean) == pytest.approx(0.0, abs=1e-9)


def test_absurd_price_near_maturity_rejected_not_hung():
    # Clean price 68 a week before maturity implies a yield above 10,000%
    b = bond(coupon_rate=0.1087, frequency=1, day_count=DayCount.ACT_360,
             issue_date=date(2021, 6, 12), maturity_date=date(2022, 6, 13))
    with pytest.raises(BondValidationError, match="implies yield above"):
        yield_from_clean_price(b, date(2022, 6, 5), 67.9)
