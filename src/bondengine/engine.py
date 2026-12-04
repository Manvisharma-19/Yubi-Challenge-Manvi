"""Batch pricing: parse term sheets, price quotes, report errors per row.

One bad row never stops a batch: it comes back with status "ERROR" and the
reason. Batches can be split across processes; results come back in input
order and are bit-for-bit identical to a single-process run.
"""

from __future__ import annotations

import csv
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from functools import partial
from pathlib import Path
from typing import Iterable

from .bond import Bond
from .calendar import WEEKENDS_ONLY, BusinessDayConvention, HolidayCalendar
from .curve import ZeroCurve, dirty_price_from_curve, z_spread
from .daycount import DayCount
from .pricing import analytics, yield_from_clean_price

OUTPUT_FIELDS = [
    "bond_id", "status", "settlement_date", "yield_to_maturity", "clean_price",
    "dirty_price", "accrued_interest", "macaulay_duration", "modified_duration",
    "convexity", "dv01", "curve_dirty_price", "z_spread_bps", "error",
]


def round_half_even(x: float, places: int = 8) -> str:
    """Round for reporting only; all internal maths stays in full precision."""
    return str(Decimal(repr(x)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN))


def parse_bond(row: dict, calendar: HolidayCalendar = WEEKENDS_ONLY) -> Bond:
    bdc = row.get("business_day_convention") or "FOLLOWING"
    return Bond(
        bond_id=row["bond_id"].strip(),
        issue_date=date.fromisoformat(row["issue_date"].strip()),
        maturity_date=date.fromisoformat(row["maturity_date"].strip()),
        coupon_rate=float(row["coupon_rate"]),
        frequency=int(row["frequency"]),
        day_count=DayCount.parse(row["day_count"]),
        face_value=float(row.get("face_value") or 100.0),
        business_day_convention=BusinessDayConvention(bdc.strip().upper()),
        calendar=calendar,
    )


def price_row(row: dict, calendar: HolidayCalendar = WEEKENDS_ONLY, curve: ZeroCurve | None = None) -> dict:
    bond_id = (row.get("bond_id") or "").strip() or "<missing>"
    try:
        bond = parse_bond(row, calendar)
        settlement = date.fromisoformat(row["settlement_date"].strip())
        quote_type = row["quote_type"].strip().upper()
        quote = float(row["quote_value"])
        if quote_type == "YIELD":
            y = quote
        elif quote_type == "CLEAN_PRICE":
            y = yield_from_clean_price(bond, settlement, quote)
        else:
            raise ValueError(f"quote_type must be YIELD or CLEAN_PRICE, got {quote_type!r}")
        a = analytics(bond, settlement, y)
        out = {
            "bond_id": bond_id,
            "status": "OK",
            "settlement_date": settlement.isoformat(),
            "yield_to_maturity": round_half_even(a.yield_to_maturity, 10),
            "clean_price": round_half_even(a.clean_price),
            "dirty_price": round_half_even(a.dirty_price),
            "accrued_interest": round_half_even(a.accrued_interest),
            "macaulay_duration": round_half_even(a.macaulay_duration),
            "modified_duration": round_half_even(a.modified_duration),
            "convexity": round_half_even(a.convexity),
            "dv01": round_half_even(a.dv01),
            "curve_dirty_price": "",
            "z_spread_bps": "",
            "error": "",
        }
        if curve is not None:
            out["curve_dirty_price"] = round_half_even(dirty_price_from_curve(bond, settlement, curve))
            out["z_spread_bps"] = round_half_even(z_spread(bond, settlement, a.clean_price, curve) * 1e4, 4)
        return out
    except (KeyError, ValueError, TypeError, OverflowError, ZeroDivisionError) as exc:
        out = {k: "" for k in OUTPUT_FIELDS}
        out.update(bond_id=bond_id, status="ERROR", error=f"{type(exc).__name__}: {exc}")
        return out


def price_batch(rows: list[dict], calendar: HolidayCalendar = WEEKENDS_ONLY,
                curve: ZeroCurve | None = None, workers: int = 1) -> list[dict]:
    fn = partial(price_row, calendar=calendar, curve=curve)
    if workers <= 1 or len(rows) < 2000:
        return [fn(r) for r in rows]
    chunk = max(1, len(rows) // (workers * 8))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(fn, rows, chunksize=chunk))


def results_digest(results: Iterable[dict]) -> str:
    """SHA-256 over canonical JSON: equal digests mean identical output."""
    h = hashlib.sha256()
    for r in results:
        h.update(json.dumps(r, sort_keys=True, separators=(",", ":")).encode())
    return h.hexdigest()


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [row for row in csv.DictReader(fh) if any((v or "").strip() for v in row.values())]


def write_csv(path: Path, results: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(results)


def load_calendar(path: Path) -> HolidayCalendar:
    if not path.exists():
        return WEEKENDS_ONLY
    return HolidayCalendar(frozenset(date.fromisoformat(r["date"].strip()) for r in read_csv(path)))


def load_curve(path: Path) -> ZeroCurve | None:
    if not path.exists():
        return None
    rows = sorted(read_csv(path), key=lambda r: float(r["tenor_years"]))
    return ZeroCurve(tuple(float(r["tenor_years"]) for r in rows), tuple(float(r["zero_rate"]) for r in rows))
