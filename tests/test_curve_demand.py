import math
from datetime import date

import pytest

from bondengine.bond import Bond
from bondengine.curve import ZeroCurve, dirty_price_from_curve, z_spread
from bondengine.daycount import DayCount
from bondengine.demand import clearing_price, estimate_elasticity
from bondengine.pricing import accrued_interest

CURVE = ZeroCurve((0.5, 1, 2, 5, 10, 30), (0.050, 0.052, 0.055, 0.060, 0.064, 0.068))


def bond(**kw):
    base = dict(bond_id="C", issue_date=date(2025, 3, 3), maturity_date=date(2032, 3, 3),
                coupon_rate=0.065, frequency=2, day_count=DayCount.THIRTY_360)
    base.update(kw)
    return Bond(**base)


def test_interpolation_and_flat_extrapolation():
    assert CURVE.zero_rate(0.1) == 0.050
    assert CURVE.zero_rate(50) == 0.068
    assert CURVE.zero_rate(3.5) == pytest.approx(0.0575, abs=1e-15)
    assert CURVE.discount(2.0) == pytest.approx(math.exp(-0.055 * 2), abs=1e-15)


@pytest.mark.parametrize("tenors, rates", [((), ()), ((1, 1), (0.05, 0.05)), ((2, 1), (0.05, 0.05)),
                                           ((0, 1), (0.05, 0.05)), ((1,), (float("nan"),))])
def test_bad_curves_rejected(tenors, rates):
    with pytest.raises(ValueError):
        ZeroCurve(tenors, rates)


def test_flat_curve_zero_coupon_matches_continuous_discounting():
    flat = ZeroCurve((1.0,), (0.06,))
    z = bond(coupon_rate=0.0, frequency=0, day_count=DayCount.ACT_365F,
             issue_date=date(2026, 1, 5), maturity_date=date(2028, 1, 5))  # both Mondays
    assert dirty_price_from_curve(z, date(2026, 1, 5), flat) == pytest.approx(100 * math.exp(-0.06 * 730 / 365))


@pytest.mark.parametrize("spread", [-0.01, 0.0, 0.0125, 0.08])
def test_z_spread_round_trip(spread):
    b = bond()
    s = date(2026, 10, 19)
    clean = dirty_price_from_curve(b, s, CURVE, spread) - accrued_interest(b, s)
    assert z_spread(b, s, clean, CURVE) == pytest.approx(spread, abs=1e-10)


def test_curve_price_decreases_with_spread():
    b, s = bond(), date(2026, 10, 19)
    assert dirty_price_from_curve(b, s, CURVE, 0.01) < dirty_price_from_curve(b, s, CURVE, 0.0)


def test_elasticity_recovered_from_exact_data():
    prices = [99.0, 99.5, 100.0, 100.5, 101.0]
    qty = [1e6 * (p / 100) ** -80 for p in prices]
    est = estimate_elasticity(prices, qty)
    assert est.elasticity == pytest.approx(-80, abs=1e-8)
    assert est.r_squared == pytest.approx(1.0, abs=1e-12)


@pytest.mark.parametrize("prices, qty", [([100, 101], [1, 2]), ([100, 100, 100], [1, 2, 3]),
                                         ([100, -1, 101], [1, 2, 3]), ([100, 101, 102], [1, 0, 3]),
                                         ([100, 101], [1, 2, 3])])
def test_elasticity_rejects_bad_input(prices, qty):
    with pytest.raises(ValueError):
        estimate_elasticity(prices, qty)


def test_clearing_price_falls_as_size_grows():
    p1 = clearing_price(100.0, 1e6, 1e6, -50)
    p2 = clearing_price(100.0, 1e6, 2e6, -50)
    p5 = clearing_price(100.0, 1e6, 5e6, -50)
    assert p1 == pytest.approx(100.0)
    assert p5 < p2 < p1


@pytest.mark.parametrize("e", [0.0, 3.0, float("inf"), float("nan")])
def test_clearing_price_requires_downward_demand(e):
    with pytest.raises(ValueError):
        clearing_price(100.0, 1e6, 2e6, e)
