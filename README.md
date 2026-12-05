# Yubi Engineering Challenge: Problem 1, High-Precision Bond Pricing Engine
Live Demo - https://yubi-challenge-manvi.onrender.com

A deterministic engine for pricing fixed-rate bonds. It reads term sheets and market quotes, builds coupon schedules, applies day-count and business-day conventions, solves yields, prices off a zero curve (with Z-spread), produces risk analytics (duration, convexity, DV01) and estimates price elasticity of demand from trade data.

## Run it (one command)

```bash
make run
```

This builds the Docker image, which **runs the whole test suite during the build** (the image only builds if every test passes), then runs the engine end to end on the sample data in `data/`. It takes about 10 seconds after the base image is downloaded.

Without `make` (for example on Windows PowerShell):

```bash
docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine
```

Other commands:

| Command | What it does |
|---|---|
| `make test` | Run all tests inside the container |
| `make bench` | Benchmark on 100,000 synthetic quotes |
| `make local-run` / `make local-test` | Same without Docker (Python 3.11+, `pip install -r requirements.txt`) |
| `docker run --rm -v "$PWD/data:/app/data" -v "$PWD/output:/app/output" yubi-bond-engine python -m bondengine price` | Price your own `data/bonds.csv` and write `output/results.csv` |

## Execution flow

```
data/bonds.csv ─┐
data/holidays ──┼─► engine.parse_bond ─► Bond (validated term sheet)
                │                          │
                │                          ▼
                │                  bond.schedule (built backwards from maturity,
                │                  end-of-month rule, front stubs, payment-date rolls)
                │                          │
                │      ┌───────────────────┼────────────────────────┐
                │      ▼                   ▼                        ▼
                │  accrued_interest   yield ⇄ price            curve pricing
                │  (day-count)        (Newton + bisection)     + Z-spread
data/curve.csv ─┘                          │
                                           ▼
                              analytics: duration, convexity, DV01
                                           │
                                           ▼
                 output/results.csv  +  SHA-256 digest of the output

data/trades.csv ─► demand.estimate_elasticity ─► clearing price and yield for larger sizes
```

Rows that fail validation never stop a batch. They come back with `status=ERROR` and a reason (the sample data has three on purpose).

## Repository layout

```
src/bondengine/
  daycount.py   30/360, 30E/360, ACT/360, ACT/365F, ACT/ACT-ISDA, ACT/ACT-ICMA
  calendar.py   holiday calendar; Following / Modified Following / Preceding / Unadjusted
  bond.py       term-sheet validation and coupon schedule generation
  pricing.py    accrued interest, price from yield, yield from price, risk analytics
  curve.py      zero curve (linear in rate, flat extrapolation), curve price, Z-spread
  demand.py     price elasticity of demand (log-log OLS) and clearing price for size
  engine.py     CSV in/out, per-row error handling, parallel batch, output digest
  benchmark.py  seeded synthetic workload and latency/throughput benchmark
  cli.py        `python -m bondengine run | price | demand | bench`
tests/          unit, oracle, edge-case, property-based (Hypothesis) and end-to-end tests
data/           sample bonds, zero curve, holidays, trade prints
```

## Input format (`data/bonds.csv`)

| Column | Example | Notes |
|---|---|---|
| bond_id | GSEC2033 | |
| issue_date, maturity_date, settlement_date | 2023-08-14 | ISO dates |
| coupon_rate | 0.0718 | decimal, not percent (7.18 is rejected) |
| frequency | 2 | 1, 2, 4, 12, or 0 for zero-coupon |
| day_count | 30/360 | any convention listed above |
| face_value | 100 | |
| quote_type, quote_value | CLEAN_PRICE, 100.85 | or YIELD, 0.0715 |
| business_day_convention | FOLLOWING | optional |

## Tests

104 tests, plus Hypothesis property tests that generate 400 random bonds per property on every run (stress-tested at 5,000 per property). Run them with `make test` or `make local-test`. See `SUBMISSION.md` for the list of invariants.
