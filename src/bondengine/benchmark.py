"""Synthetic workload generator and benchmark (seeded, so it is reproducible)."""

from __future__ import annotations

import os
import random
import statistics
import time
from datetime import date, timedelta

from .engine import parse_bond, price_batch, price_row, results_digest
from .pricing import clean_price_from_yield

CONVENTIONS = ["30/360", "30E/360", "ACT/360", "ACT/365F", "ACT/ACT-ICMA", "ACT/ACT-ISDA"]


def synthetic_rows(n: int, seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        issue = date(2015, 1, 1) + timedelta(days=rng.randrange(0, 3650))
        tenor_years = rng.choice([1, 2, 3, 5, 7, 10, 15, 20, 30])
        maturity = issue + timedelta(days=int(365.25 * tenor_years) + rng.randrange(-20, 20))
        life = (maturity - issue).days
        settlement = issue + timedelta(days=rng.randrange(0, life))
        zero = rng.random() < 0.05
        frequency = 0 if zero else rng.choice([1, 2, 2, 4, 12])
        coupon = 0.0 if zero else round(rng.uniform(0.005, 0.12), 4)
        y = round(rng.uniform(-0.005, 0.15), 6)
        row = {
            "bond_id": f"SYN{i:07d}",
            "issue_date": issue.isoformat(),
            "maturity_date": maturity.isoformat(),
            "coupon_rate": str(coupon),
            "frequency": str(frequency),
            "day_count": rng.choice(CONVENTIONS),
            "face_value": "100",
            "settlement_date": settlement.isoformat(),
            "quote_type": "YIELD",
            "quote_value": str(y),
        }
        if rng.random() < 0.5:
            # Half the quotes are prices. They are derived from a realistic yield so
            # the workload exercises the yield solver without absurd quotes
            # (a price of 60 a week before maturity implies a yield above 10,000%).
            clean = clean_price_from_yield(parse_bond(row), settlement, y)
            row["quote_type"], row["quote_value"] = "CLEAN_PRICE", f"{clean:.4f}"
        rows.append(row)
    return rows


def _pct(sorted_values: list[float], q: float) -> float:
    k = max(0, min(len(sorted_values) - 1, round(q * (len(sorted_values) - 1))))
    return sorted_values[k]


def run_benchmark(n: int = 20000, workers: int | None = None, seed: int = 42) -> dict:
    rows = synthetic_rows(n, seed)
    workers = workers or min(4, os.cpu_count() or 1)

    latencies_us = []
    single = []
    for r in rows[: min(n, 5000)]:
        t0 = time.perf_counter_ns()
        single.append(price_row(r))
        latencies_us.append((time.perf_counter_ns() - t0) / 1000)
    latencies_us.sort()

    t0 = time.perf_counter()
    serial = price_batch(rows, workers=1)
    serial_s = time.perf_counter() - t0

    t0 = time.perf_counter()
    parallel = price_batch(rows, workers=workers)
    parallel_s = time.perf_counter() - t0

    return {
        "quotes": n,
        "workers": workers,
        "latency_us_p50": round(_pct(latencies_us, 0.50), 1),
        "latency_us_p95": round(_pct(latencies_us, 0.95), 1),
        "latency_us_p99": round(_pct(latencies_us, 0.99), 1),
        "latency_us_mean": round(statistics.fmean(latencies_us), 1),
        "serial_quotes_per_s": round(n / serial_s),
        "parallel_quotes_per_s": round(n / parallel_s),
        "speedup": round(serial_s / parallel_s, 2),
        "errors": sum(1 for r in serial if r["status"] != "OK"),
        "deterministic": results_digest(serial) == results_digest(parallel),
    }
