**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine
**Candidate Name:** Manvi Sharma
**Institution & Roll Identifier:** VIT Bhopal University | 23BAI10777
**GitHub Repository Link:**https://github.com/Manvisharma-19/Yubi-Challenge-Manvi.git
**Target Commit Hash:** <fill in after the final push: `git rev-parse HEAD`>

## 1. Problem Definition
Price fixed-rate bonds exactly and repeatably: turn a term sheet and a quote (yield or price) into clean/dirty price, accrued interest, yield and risk. The difficulty is the conventions (day counts, schedules, stubs, holidays). A wrong convention means a wrong price.

## 2. Solution Approach with Use Case
A desk user puts term sheets and quotes in `bonds.csv` and runs `make run`:
1. Rows are validated. Bad rows are rejected with a reason and the batch continues.
2. The coupon schedule is built backwards from maturity.
3. Yield quotes are priced; price quotes are solved for yield.
4. Duration, convexity, DV01 and Z-spread over the zero curve are added.
5. Demand elasticity from trade prints estimates where 2× or 5× the usual size clears.

**Trade-offs:** float64 with exactly rounded summation (`math.fsum`) instead of `Decimal`: about 15 significant digits is far below a price tick, and `Decimal` handles fractional powers poorly. Half-even rounding is applied only on output. Runtime uses the standard library only, so there is no dependency risk.

## 3. User Interface Design
A CLI (`run`, `price`, `demand`, `bench`) with CSV in and out. Each run prints a SHA-256 of its output, which proves that the same input gives the same output.

## 4. System Architecture & Technical Approach
- **Pricing:** dirty = Σ CFᵢ/(1+y/f)^(w+i), where w is the remaining fraction of the current period under the bond's day count. Clean = dirty − accrued.
- **Schedule:** dates are computed as maturity − k·step months (never by stepping from date to date), so the 31st doesn't drift. End-of-month rule; front stubs keep their ICMA reference period. Accrual uses unadjusted dates; payments roll by business-day convention.
- **Yield solver:** Newton's method with an analytic derivative (typically 3–6 iterations), damped when it overshoots below y = −f, with bisection as a fallback. Price is strictly decreasing in yield, so the root is unique.
- **Curve:** continuous zero rates, linear interpolation, flat extrapolation. Z-spread is found by bisection.
- **Demand:** ln Q = a + e·ln P by OLS. Clearing price P(Q) = P₀(Q/Q₀)^(1/e).
- **Batching:** rows are independent; a process pool preserves input order.

## 5. Invariants, Concurrency & Edge Conditions
Guaranteed and tested:
- dirty = clean + accrued
- price → yield → price round trip within 1e-9
- price strictly decreases as yield rises
- 0 ≤ accrued ≤ current coupon
- Macaulay duration ≤ time to maturity
- DV01 and convexity are positive
- schedule contiguous to maturity
- parallel output bit-identical to serial

Seven of these are Hypothesis property tests over random bonds (all conventions, stubs, leap years, month ends, yields −2% to 40%); 35,000 cases passed under stress. Oracle tests compare against closed forms and published values (ISDA ACT/ACT example, textbook 92.5613).

Edge cases: settlement on a coupon date, stubs, Modified Following at month end, negative yields, zero-coupon bonds, near-maturity bonds, absurd quotes, a percent given as a decimal, unknown conventions, malformed rows.

## 6. Empirical Benchmarks & Performance Metrics
Environment: 2 vCPU Xeon @ 2.30 GHz, Python 3.13. Workload: 100,000 seeded synthetic quotes, half yields and half prices, six conventions, frequencies 0/1/2/4/12, tenors up to 30 years. *(Replace with `make bench` results from your laptop.)*

| Metric | Value |
|---|---|
| Latency p50 / p95 / p99 | 119 / 823 / 1,501 µs |
| Throughput, 1 / 2 cores | 4,730 / 9,760 quotes/s |
| Errors on valid input | 0 |
| Serial vs parallel digest | identical |

The p99 comes from monthly 30-year bonds (360 cash flows) that also need a yield solve.

## 7. Trade-Off Analysis & Scalability Limits
- I chose readability and exact conventions over raw speed; pure Python is roughly 100× slower than compiled code.
- **Bottlenecks at 10×:** the per-cash-flow Python loop; the schedule is rebuilt for every quote; pickling between processes.
- **Remediation:** cache schedules by term-sheet hash; vectorise discounting with NumPy; port the core to Rust (PyO3), using the current tests as the parity oracle; shard batches horizontally, since pricing is stateless.

## 8. AI Assistance Audit Log
Tools used: Claude (code generation, test design). Property tests caught these flaws in its generated code:
1. **Solver overflow.** The bisection fallback started at y = −f + 1e-9, so (1+y/f)^(−t) overflowed on long bonds (found on a 34-year, 25%-coupon bond at 0% yield). Fix: damp Newton overshoots; move the lower bracket towards −f, treating overflow as an infinite price.
2. **Negative clean prices accepted.** Only the dirty price was checked, so a clean price of −1 "solved" to a 3,691% yield. Fix: reject non-positive clean prices.
3. **Zero time under 30/360.** 30/360 counts Dec 30 → Dec 31 as zero days, so the price stops depending on yield and the solver returned its starting guess. Fix: explicit "yield undefined" error, plus a test.
