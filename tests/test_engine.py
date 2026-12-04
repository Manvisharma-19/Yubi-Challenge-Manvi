from pathlib import Path

import pytest

from bondengine.benchmark import synthetic_rows
from bondengine.cli import main
from bondengine.engine import price_batch, price_row, results_digest, round_half_even

ROOT = Path(__file__).resolve().parents[1]

GOOD = {
    "bond_id": "G1", "issue_date": "2023-08-14", "maturity_date": "2033-08-14", "coupon_rate": "0.0718",
    "frequency": "2", "day_count": "30/360", "face_value": "100", "settlement_date": "2026-12-07",
    "quote_type": "CLEAN_PRICE", "quote_value": "100.85",
}


def test_good_row_prices():
    r = price_row(GOOD)
    assert r["status"] == "OK"
    assert float(r["accrued_interest"]) == pytest.approx(100 * 0.0718 * 113 / 360, abs=1e-8)


@pytest.mark.parametrize("field, value", [
    ("issue_date", "2023-13-40"), ("coupon_rate", "abc"), ("frequency", "3"), ("day_count", "ACT/999"),
    ("quote_type", "SPREAD"), ("quote_value", "nan"), ("quote_value", "-1"), ("settlement_date", "2040-01-01"),
    ("coupon_rate", "7.18"),
])
def test_bad_rows_are_reported_not_raised(field, value):
    r = price_row({**GOOD, field: value})
    assert r["status"] == "ERROR" and r["error"]


def test_missing_column_is_reported():
    row = dict(GOOD)
    del row["maturity_date"]
    assert price_row(row)["status"] == "ERROR"


def test_parallel_batch_is_bit_identical_to_serial():
    rows = synthetic_rows(3000, seed=11)
    serial = price_batch(rows, workers=1)
    parallel = price_batch(rows, workers=3)
    assert [r["bond_id"] for r in parallel] == [r["bond_id"] for r in rows]  # order preserved
    assert results_digest(serial) == results_digest(parallel)


def test_synthetic_workload_has_no_unexpected_errors():
    results = price_batch(synthetic_rows(2000, seed=5))
    errors = [r for r in results if r["status"] != "OK"]
    assert not errors, errors[:3]


def test_round_half_even():
    assert round_half_even(2.5, 0) == "2"
    assert round_half_even(3.5, 0) == "4"
    assert round_half_even(0.123456785, 8) == "0.12345678"


def test_cli_end_to_end(tmp_path, capsys):
    out = tmp_path / "results.csv"
    assert main(["run", "--data", str(ROOT / "data"), "--out", str(out), "--n", "2000"]) == 0
    text = capsys.readouterr().out
    assert "9/12 priced" in text and "deterministic: True" in text
    assert out.read_text().count("\n") == 13  # header + 12 rows
