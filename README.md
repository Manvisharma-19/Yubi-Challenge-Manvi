<div align="center">

# 📈 High-Precision Bond Pricing Engine

**Yubi Engineering Campus Challenge · Problem 1**

A deterministic, fully tested engine that turns bond term sheets and market quotes into exact prices, yields and risk numbers, with every market convention handled correctly.

🌐 **Live Demo:** https://yubi-challenge-manvi.onrender.com

**Manvi Sharma** · VIT Bhopal University · 23BAI10777

</div>

---

## ⚡ Quick Start: one command

```bash
make run
```

That single command:

1. 🐳 builds the Docker image, with every dependency pinned to an exact version
2. 🧪 **runs all 104 tests during the build**, so the image only exists if every test passes
3. 🚀 prices the sample bonds end to end, runs the demand analysis and a 20,000-quote benchmark

**Total time: about 10 seconds** once the base image is downloaded (the limit is 3 minutes).

<details>
<summary><b>No <code>make</code>? (Windows PowerShell)</b></summary>

```bash
docker build -t yubi-bond-engine .
docker run --rm yubi-bond-engine
```
</details>

<details>
<summary><b>Sample output</b></summary>

```
Bond        Status  YTM %          Clean          Accrued      ModDur      DV01       Z bps
-----------------------------------------------------------------------------------------------
GSEC2033    OK      7.0158         100.850000     2.253722     5.1354      0.05295    66.13
GSEC2053    OK      7.1500         101.768614     3.406667     11.3930     0.11983    41.31
UST2035     OK      4.4726         98.406250      1.316576     7.0892      0.07070    -194.07
CORP2029E   OK      9.2500         99.346313      0.902192     1.9181      0.01923    334.43
EUR2031     OK      2.9643         94.200000      1.091667     4.0019      0.03813    -311.67
TBILL2027   OK      5.6000         97.342525      0.000000     0.4744      0.00462    0.65
CPMM2027    OK      8.3500         99.901428      0.607500     0.6505      0.00654    278.29
STUB2031    OK      7.0000         98.091590      0.621585     3.8244      0.03775    83.13
NEGY2028    OK      -0.4000        100.579209     0.084658     1.1571      0.01165    -603.69
BAD_MAT     ERROR   BondValidationError: BAD_MAT: settlement 2026-12-07 is on/after maturity, no cash flows remain
BAD_DC      ERROR   ValueError: Unknown day-count convention: 'ACT/999'
BAD_PX      ERROR   BondValidationError: BAD_PX: clean price -5.0 must be positive

9/12 priced, 3 rejected with a reason -> output/results.csv
Output SHA-256 (same input => same hash): 9683fcbe...
```
The three `ERROR` rows are bad inputs, placed in the sample on purpose: a bad row is rejected with a clear reason and never stops the batch.
</details>

---

## ✨ Highlights

| | Feature | Details |
|---|---|---|
| 📅 | **6 day-count conventions** | 30/360, 30E/360, ACT/360, ACT/365F, ACT/ACT-ISDA, ACT/ACT-ICMA |
| 🗓️ | **Real coupon schedules** | built backwards from maturity, end-of-month rule, short front stubs, holiday calendars, 4 business-day conventions |
| 💰 | **Price ⇄ yield** | clean / dirty price, accrued interest; Newton solver with a guaranteed bisection fallback; negative yields supported |
| 📊 | **Risk analytics** | Macaulay & modified duration, convexity, DV01, all checked against finite differences |
| 📈 | **Market data** | zero-curve pricing and Z-spread solving |
| 🛒 | **Price elasticity of demand** | fitted from trade prints; estimates the price at which a larger sale clears |
| 🔁 | **Deterministic** | same input → bit-identical output, even across parallel workers (verified by SHA-256) |
| 🛡️ | **Never crashes on bad data** | every invalid row is rejected with a reason; the rest of the batch continues |
| 🌐 | **Web UI** | interactive calculator, CSV batch pricing and demand explorer, [live on Render](https://yubi-challenge-manvi.onrender.com) |

---

## 🌐 Web Interface

**Live:** https://yubi-challenge-manvi.onrender.com
*(free hosting: the first load can take ~1 minute while the server wakes up)*

| Tab | What you can do |
|---|---|
| **Single bond** | enter any term sheet and get yield, prices, duration, convexity, DV01, a price–yield curve and the full cash-flow schedule |
| **Batch pricing** | upload a CSV of bonds, price them all at once, download the results |
| **Demand elasticity** | see the fitted demand curve, then slide to see how much the price drops when selling 2×–10× the usual size |

Run it locally:

```bash
pip install -r app/requirements.txt
make web          # opens http://localhost:8501
```

The web app is only a user interface over the same engine. The graded command is still `make run`.

---

## 🏗️ Architecture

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

### Key formulas

| Quantity | Formula |
|---|---|
| Dirty price | `P = Σ CFᵢ / (1 + y/f)^(w + i)`, where `w` is the remaining fraction of the current coupon period |
| Clean price | `Clean = Dirty − Accrued` |
| Modified duration | `−(1/P) · dP/dy` |
| DV01 | `−dP/dy × 0.0001` |
| Demand curve | `ln Q = a + e · ln P`  →  clearing price `P(Q) = P₀ · (Q/Q₀)^(1/e)` |

---

## 🧪 Testing & Invariants

**104 automated tests**, including **property-based tests** (Hypothesis) that generate hundreds of random bonds on every run, with random conventions, stubs, leap years, month-ends and yields from −2% to 40%. They were stress-tested on **35,000 random bonds with zero failures**.

**Guaranteed invariants:**

- ✅ `dirty price = clean price + accrued interest`
- ✅ price → yield → price round trip within 1e-9
- ✅ price strictly decreases as yield rises
- ✅ `0 ≤ accrued interest ≤ current coupon`
- ✅ Macaulay duration ≤ time to maturity
- ✅ DV01 > 0 and convexity > 0
- ✅ coupon schedule is contiguous and ends exactly at maturity
- ✅ parallel output is bit-identical to serial output

**Oracle tests** compare results against independent closed-form formulas and published reference values (the ISDA ACT/ACT worked example; the textbook value of 92.5613 for a 10-year 5% bond at a 6% yield).

```bash
make test         # inside Docker
make local-test   # without Docker
```

---

## 🚀 Performance

Measured on a Lenovo laptop (Docker Desktop, Python 3.12.7), 20,000 seeded synthetic quotes mixing all conventions and quote types:

| Metric | Result |
|---|---|
| Latency p50 / p95 / p99 | **140 / 1,033 / 2,007 µs** |
| Throughput, 1 process | 3,989 quotes/s |
| Throughput, 4 processes | **12,594 quotes/s** (3.16× speedup) |
| Errors on valid input | **0** |
| Serial vs parallel output | **bit-identical** |
| Full `make run` | **10.6 s** |

```bash
make bench        # 100,000-quote benchmark
```

---

## 📁 Project Structure

```
├── src/bondengine/
│   ├── daycount.py     # 6 day-count conventions
│   ├── calendar.py     # holidays + Following / Modified Following / Preceding / Unadjusted
│   ├── bond.py         # term-sheet validation, coupon schedule generation
│   ├── pricing.py      # accrued interest, price ⇄ yield, risk analytics
│   ├── curve.py        # zero curve, curve pricing, Z-spread
│   ├── demand.py       # price elasticity of demand, clearing price
│   ├── engine.py       # CSV in/out, per-row errors, parallel batch, SHA-256 digest
│   ├── benchmark.py    # seeded workload, latency & throughput
│   └── cli.py          # python -m bondengine run | price | demand | bench
├── tests/              # unit, oracle, edge-case, property-based, end-to-end
├── data/               # sample bonds, zero curve, holidays, trade prints
├── app/                # Streamlit web UI
├── Dockerfile          # pinned image; build fails if any test fails
├── Makefile            # make run / test / bench / web
├── render.yaml         # Render deployment config
├── README.md
└── SUBMISSION.md       # technical write-up
```

---

## 📥 Input Format

`data/bonds.csv`:

| Column | Example | Notes |
|---|---|---|
| `bond_id` | GSEC2033 | |
| `issue_date`, `maturity_date`, `settlement_date` | 2023-08-14 | ISO dates |
| `coupon_rate` | 0.0718 | decimal, not percent (7.18 is rejected) |
| `frequency` | 2 | 1, 2, 4, 12, or 0 for zero-coupon |
| `day_count` | 30/360 | any convention listed above |
| `face_value` | 100 | |
| `quote_type`, `quote_value` | CLEAN_PRICE, 100.85 | or YIELD, 0.0715 |
| `business_day_convention` | FOLLOWING | optional |

Price your own file:

```bash
docker run --rm -v "$PWD/data:/app/data" -v "$PWD/output:/app/output" yubi-bond-engine python -m bondengine price
```

---

## 🧠 Design Decisions

| Decision | Why |
|---|---|
| **float64 + `math.fsum`** rather than `Decimal` | about 15 significant digits is far below a price tick; `math.fsum` gives exactly rounded, order-independent sums, which makes output deterministic. Rounding (half-even) is applied only on output. |
| **Newton's method + bisection fallback** | Newton converges in 3–6 steps; bisection guarantees convergence because price is strictly monotonic in yield |
| **Coupon dates computed from maturity, not stepped** | prevents day drift (a 31st would otherwise get stuck on the 28th after February) |
| **Standard library only at runtime** | no dependency risk, fully reproducible |
| **Tests run inside the Docker build** | an image that builds is an image that passes |

See **[SUBMISSION.md](SUBMISSION.md)** for the full technical write-up, scalability analysis and AI-assistance audit log.

---

<div align="center">

Built by **Manvi Sharma** for the Yubi Engineering Campus Challenge

</div>
