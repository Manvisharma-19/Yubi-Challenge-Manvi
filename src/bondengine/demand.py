"""Price elasticity of demand for a bond.

Elasticity e = (% change in quantity demanded) / (% change in price). We fit
the constant-elasticity model  ln Q = a + e * ln P  by ordinary least squares
on observed (price, quantity) pairs, such as executed trades or RFQ responses.

The fitted curve answers a practical desk question: "if I need to sell Q
instead of the usual Q0, what price clears the market?"  Inverting the model:
    P(Q) = P0 * (Q / Q0) ** (1 / e)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class ElasticityEstimate:
    elasticity: float
    intercept: float
    r_squared: float
    std_error: float
    n_obs: int


def estimate_elasticity(prices: Sequence[float], quantities: Sequence[float]) -> ElasticityEstimate:
    if len(prices) != len(quantities):
        raise ValueError("prices and quantities must have the same length")
    n = len(prices)
    if n < 3:
        raise ValueError("need at least 3 observations to estimate elasticity")
    for p, q in zip(prices, quantities):
        if not (math.isfinite(p) and math.isfinite(q)) or p <= 0 or q <= 0:
            raise ValueError("prices and quantities must be positive and finite")
    x = [math.log(p) for p in prices]
    y = [math.log(q) for q in quantities]
    mx, my = math.fsum(x) / n, math.fsum(y) / n
    sxx = math.fsum((xi - mx) ** 2 for xi in x)
    if sxx < 1e-18:
        raise ValueError("all prices are identical; elasticity is not identifiable")
    sxy = math.fsum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    slope = sxy / sxx
    intercept = my - slope * mx
    residuals = [yi - (intercept + slope * xi) for xi, yi in zip(x, y)]
    ss_res = math.fsum(r * r for r in residuals)
    ss_tot = math.fsum((yi - my) ** 2 for yi in y)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    std_error = math.sqrt(ss_res / (n - 2) / sxx) if n > 2 else float("nan")
    return ElasticityEstimate(slope, intercept, r2, std_error, n)


def clearing_price(ref_price: float, ref_quantity: float, quantity: float, elasticity: float) -> float:
    """Price at which `quantity` is absorbed, given the curve through (ref_price, ref_quantity)."""
    if ref_price <= 0 or ref_quantity <= 0 or quantity <= 0:
        raise ValueError("prices and quantities must be positive")
    if not math.isfinite(elasticity) or elasticity >= 0:
        raise ValueError("demand elasticity must be negative and finite (downward-sloping demand)")
    return ref_price * (quantity / ref_quantity) ** (1.0 / elasticity)
