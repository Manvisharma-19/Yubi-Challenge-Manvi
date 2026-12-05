**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** Manvi Sharma
**Institution & Roll Identifier:** VIT Bhopal University | 23BAI10777
**GitHub Repository Link:** https://github.com/Manvisharma-19/Yubi-Challenge-Manvi
**Target Commit Hash:** <fill in after the final push: `git rev-parse --short HEAD`>
**Live Demo:** https://yubi-challenge-manvi.onrender.com


## 1. Problem Definition
Turn a bond's term sheet and a market quote (yield or price) into clean/dirty price, accrued interest, yield and risk, **exactly and identically on every run**. The hard part is the conventions (day counts, schedules, stubs, holidays). A wrong convention gives a wrong price, so correctness must be *proven by tests*.

## 2. Solution Approach with Use Case
**User flow:** an analyst fills `bonds.csv` and runs `make run`:
1. **Validate:** bad rows are rejected *with a reason*; the batch continues.
2. **Schedule:** coupon dates built backwards from maturity.
3. **Price ⇄ yield:** yield quotes are priced; price quotes are solved for yield.
4. **Risk:** duration, convexity, DV01 and Z-spread are added.
5. **Liquidity:** demand elasticity from trade prints estimates the clearing price for 2× or 5× the usual size.

**Trade-offs:**
- **float64 + `math.fsum`, not `Decimal`:** ~15 digits is far below a price tick; `fsum` is exactly rounded and order-independent; `Decimal` handles fractional powers poorly. Rounding happens only on output.
- **Standard library only:** no dependency risk.
- **Tests inside the Docker build:** an image that builds is an image that passes.

## 3. User Interface Design
- **CLI:** `run`, `price`, `demand`, `bench`; CSV in/out; each run prints a SHA-256 of its output.
- **Web UI (Streamlit on Render):** bond calculator with price–yield curve and cash flows, batch CSV pricing, demand slider; no pricing logic of its own.

## 4. System Architecture & Technical Approach
**Formulation**
- Dirty = Σ CFᵢ/(1+y/f)^(w+i), where w is the remaining fraction of the current period under the bond's day count. Clean = Dirty − Accrued.
- Modified duration = −(1/P)·dP/dy; DV01 = −dP/dy × 10⁻⁴.
- Demand: ln Q = a + e·ln P (OLS); clearing price P(Q) = P₀(Q/Q₀)^(1/e).

**Algorithms & data structures**
- **Schedule:** dates are computed as maturity − k·step months, never stepped from date to date, so the 31st doesn't drift. End-of-month rule; front stubs keep their ICMA reference period. Accrual uses unadjusted dates; payments roll by business-day convention.
- **Yield solver:** Newton with an analytic derivative (typically 3–6 iterations), damped near y = −f, with a guaranteed bisection fallback. Price is strictly monotonic in yield, so the root is unique.
- **Curve:** linearly interpolated zero rates; Z-spread by bisection.
- **Batching:** stateless pricing on immutable dataclasses; an order-preserving process pool.

## 5. Invariants, Concurrency & Edge Conditions
**Guaranteed and tested:** dirty = clean + accrued · price→yield→price round trip within 1e-9 · price strictly decreasing in yield · 0 ≤ accrued ≤ coupon · Macaulay duration ≤ maturity · DV01, convexity > 0 · schedule contiguous to maturity · **parallel output bit-identical to serial**.

Seven are **Hypothesis property tests** over random bonds (all conventions, stubs, leap years, yields −2% to 40%); **35,000 cases passed** under stress. Oracle tests check closed forms and published values (ISDA ACT/ACT example; textbook 92.5613).

**Edge cases:** settlement on a coupon date, stubs, month-end rolls, negative yields, zero-coupon and near-maturity bonds, absurd quotes, percent-as-decimal, unknown conventions, malformed rows.

## 6. Empirical Benchmarks & Performance Metrics
**Environment:** Lenovo laptop, Docker Desktop (Windows), Python 3.12.7. **Workload:** 20,000 seeded synthetic quotes, half yields and half prices, all conventions and frequencies, tenors up to 30 years.

- **Latency p50 / p95 / p99:** 140 / 1,033 / 2,007 µs
- **Throughput, 1 / 4 processes:** 3,989 / 12,594 quotes/s (3.16×)
- **Errors on valid input:** 0 · **Serial vs parallel digest:** identical
- **Full `make run`:** 10.6 s (limit 3 min)

p99 comes from monthly 30-year bonds (360 cash flows) needing a yield solve.

## 7. Trade-Off Analysis & Scalability Limits
- **Trade-off:** exact conventions and readability over raw speed (pure Python ≈100× slower than compiled).
- **Bottlenecks at 10×:** the per-cash-flow Python loop; schedules rebuilt per quote; inter-process pickling.
- **Remediation:** cache schedules by term-sheet hash; vectorise with NumPy; port the hot loop to Rust (PyO3), with today's tests as the parity oracle; shard horizontally (pricing is stateless).

## 8. AI Assistance Audit Log
**Tools:** Claude (code generation, test design). Property tests caught these flaws in its generated code:
1. **Solver overflow.** The bisection fallback started at y = −f + 1e-9, so (1+y/f)^(−t) overflowed on long bonds (found on a 34-year, 25%-coupon bond). **Fix:** damp Newton overshoots; treat overflow as an infinite price.
2. **Negative clean prices accepted.** Only the dirty price was checked, so a clean price of −1 "solved" to a 3,691% yield. **Fix:** reject non-positive clean prices.
3. **Zero time under 30/360.** Dec 30 → Dec 31 counts as zero days, so price stopped depending on yield and the solver returned its starting guess. **Fix:** explicit "yield undefined" error, plus a test.
