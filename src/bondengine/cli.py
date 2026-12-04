"""Command-line entry point.

    python -m bondengine run    # price sample data, demand analysis, quick benchmark
    python -m bondengine price  --bonds my.csv --out results.csv
    python -m bondengine bench  --n 100000 --workers 4
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from datetime import date
from pathlib import Path

from .benchmark import run_benchmark
from .demand import clearing_price, estimate_elasticity
from .engine import (
    load_calendar, load_curve, parse_bond, price_batch, read_csv, results_digest, write_csv,
)
from .pricing import yield_from_clean_price


def _print_table(results: list[dict]) -> None:
    cols = [("bond_id", 10), ("status", 6), ("yield_to_maturity", 13), ("clean_price", 13),
            ("accrued_interest", 11), ("modified_duration", 10), ("dv01", 9), ("z_spread_bps", 9)]
    heads = ["Bond", "Status", "YTM %", "Clean", "Accrued", "ModDur", "DV01", "Z bps"]
    print("  ".join(h.ljust(w) for h, (_, w) in zip(heads, cols)))
    print("-" * 95)
    for r in results:
        if r["status"] != "OK":
            print(f"{r['bond_id']:<10}  ERROR   {r['error']}")
            continue
        vals = [
            r["bond_id"], r["status"], f"{float(r['yield_to_maturity']) * 100:.4f}",
            f"{float(r['clean_price']):.6f}", f"{float(r['accrued_interest']):.6f}",
            f"{float(r['modified_duration']):.4f}", f"{float(r['dv01']):.5f}",
            f"{float(r['z_spread_bps']):.2f}" if r["z_spread_bps"] else "-",
        ]
        print("  ".join(v.ljust(w) for v, (_, w) in zip(vals, cols)))


def cmd_price(args) -> int:
    data = Path(args.data)
    calendar = load_calendar(data / "holidays.csv")
    curve = load_curve(data / "curve.csv")
    rows = read_csv(Path(args.bonds) if args.bonds else data / "bonds.csv")
    results = price_batch(rows, calendar, curve, workers=args.workers)
    out = Path(args.out)
    write_csv(out, results)
    _print_table(results)
    ok = sum(r["status"] == "OK" for r in results)
    print(f"\n{ok}/{len(results)} priced, {len(results) - ok} rejected with a reason -> {out}")
    print(f"Output SHA-256 (same input => same hash): {results_digest(results)}")
    return 0


def cmd_demand(args) -> int:
    data = Path(args.data)
    trades = read_csv(data / "trades.csv")
    bond_rows = {r["bond_id"]: r for r in read_csv(data / "bonds.csv")}
    calendar = load_calendar(data / "holidays.csv")
    print("\nPrice elasticity of demand (log-log OLS on trade prints)")
    print("-" * 95)
    for bond_id in sorted({t["bond_id"] for t in trades}):
        rows = [t for t in trades if t["bond_id"] == bond_id]
        est = estimate_elasticity([float(t["price"]) for t in rows], [float(t["quantity"]) for t in rows])
        print(f"{bond_id}: elasticity {est.elasticity:.2f} (std err {est.std_error:.2f}, "
              f"R^2 {est.r_squared:.3f}, n={est.n_obs})")
        if est.elasticity >= 0 or bond_id not in bond_rows:
            print("   demand curve not downward-sloping; no clearing-price estimate")
            continue
        bond = parse_bond(bond_rows[bond_id], calendar)
        settle = date.fromisoformat(bond_rows[bond_id]["settlement_date"])
        # anchor on the fitted curve at the average traded price
        p0 = sum(float(t["price"]) for t in rows) / len(rows)
        q0 = math.exp(est.intercept + est.elasticity * math.log(p0))
        for mult in (1, 2, 5):
            p = clearing_price(p0, q0, q0 * mult, est.elasticity)
            y = yield_from_clean_price(bond, settle, p)
            print(f"   sell {mult}x usual size ({q0 * mult:,.0f}): clearing price {p:.4f}, yield {y * 100:.3f}%")
    return 0


def cmd_bench(args) -> int:
    print(f"\nBenchmark: {args.n:,} synthetic quotes (seeded), mixed conventions and quote types")
    print("-" * 95)
    for k, v in run_benchmark(args.n, args.workers or None).items():
        print(f"{k:>24}: {v}")
    return 0


def cmd_run(args) -> int:
    start = time.perf_counter()
    cmd_price(args)
    cmd_demand(args)
    cmd_bench(args)
    print(f"\nEnd-to-end run finished in {time.perf_counter() - start:.1f}s")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bondengine", description="Deterministic bond pricing engine")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, fn in (("run", cmd_run), ("price", cmd_price), ("demand", cmd_demand), ("bench", cmd_bench)):
        p = sub.add_parser(name)
        p.add_argument("--data", default="data", help="folder with bonds/curve/holidays/trades CSVs")
        p.add_argument("--bonds", default=None, help="bonds CSV (default: <data>/bonds.csv)")
        p.add_argument("--out", default="output/results.csv")
        p.add_argument("--n", type=int, default=20000, help="benchmark size")
        p.add_argument("--workers", type=int, default=0, help="processes (0 = auto)")
        p.set_defaults(func=fn)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
