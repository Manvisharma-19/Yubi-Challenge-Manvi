"""Web demo for the bond pricing engine (Streamlit).

Run locally:   pip install -r app/requirements.txt
               streamlit run app/streamlit_app.py
The engine itself lives in src/bondengine; this file is only a user interface.
"""

from __future__ import annotations

import io
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bondengine.bond import Bond, BondValidationError  # noqa: E402
from bondengine.calendar import BusinessDayConvention  # noqa: E402
from bondengine.daycount import DayCount  # noqa: E402
from bondengine.demand import clearing_price, estimate_elasticity  # noqa: E402
from bondengine.engine import (  # noqa: E402
    OUTPUT_FIELDS, load_calendar, load_curve, price_batch, read_csv,
)
from bondengine.pricing import (  # noqa: E402
    analytics, clean_price_from_yield, yield_from_clean_price,
)

DATA = ROOT / "data"
FREQUENCIES = {"Annual (1)": 1, "Semiannual (2)": 2, "Quarterly (4)": 4, "Monthly (12)": 12, "Zero-coupon (0)": 0}

st.set_page_config(page_title="Bond Pricing Engine", page_icon="📈", layout="wide")


@st.cache_resource
def market_data():
    return load_calendar(DATA / "holidays.csv"), load_curve(DATA / "curve.csv")


calendar, curve = market_data()

st.title("📈 High-Precision Bond Pricing Engine")
st.caption("Yubi Engineering Challenge · Problem 1 · Manvi Sharma (23BAI10777)")

tab_single, tab_batch, tab_demand = st.tabs(["Single bond", "Batch pricing (CSV)", "Demand elasticity"])

# --------------------------------------------------------------------------- single bond
with tab_single:
    left, right = st.columns([1, 2])
    with left:
        st.subheader("Term sheet")
        bond_id = st.text_input("Bond ID", "GSEC2033")
        issue = st.date_input("Issue date", date(2023, 8, 14), min_value=date(1950, 1, 1), max_value=date(2100, 1, 1))
        maturity = st.date_input("Maturity date", date(2033, 8, 14), min_value=date(1950, 1, 1), max_value=date(2150, 1, 1))
        freq_label = st.selectbox("Coupon frequency", list(FREQUENCIES), index=1)
        frequency = FREQUENCIES[freq_label]
        coupon_pct = st.number_input("Coupon rate (%)", 0.0, 100.0, 0.0 if frequency == 0 else 7.18, step=0.01,
                                     disabled=frequency == 0)
        day_count = st.selectbox("Day count", [d.value for d in DayCount], index=4)
        bdc = st.selectbox("Business-day convention", [b.value for b in BusinessDayConvention], index=1)
        face = st.number_input("Face value", 1.0, 1e12, 100.0, step=100.0)
        st.subheader("Quote")
        settlement = st.date_input("Settlement date", date(2026, 12, 7), min_value=date(1950, 1, 1), max_value=date(2150, 1, 1))
        quote_type = st.radio("Quote type", ["Clean price", "Yield (%)"], horizontal=True)
        default_quote = 100.85 if quote_type == "Clean price" else 7.0
        quote = st.number_input(quote_type, value=default_quote, step=0.01, format="%.4f")

    with right:
        try:
            bond = Bond(
                bond_id=bond_id or "BOND", issue_date=issue, maturity_date=maturity,
                coupon_rate=0.0 if frequency == 0 else coupon_pct / 100, frequency=frequency,
                day_count=DayCount(day_count), face_value=face,
                business_day_convention=BusinessDayConvention(bdc), calendar=calendar,
            )
            if quote_type == "Clean price":
                y = yield_from_clean_price(bond, settlement, quote * face / 100)
            else:
                y = quote / 100
            a = analytics(bond, settlement, y)

            st.subheader("Results")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Yield to maturity", f"{a.yield_to_maturity * 100:.4f}%")
            c2.metric("Clean price", f"{a.clean_price:,.6f}")
            c3.metric("Accrued interest", f"{a.accrued_interest:,.6f}")
            c4.metric("Dirty price", f"{a.dirty_price:,.6f}")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Macaulay duration", f"{a.macaulay_duration:.4f} y")
            c2.metric("Modified duration", f"{a.modified_duration:.4f}")
            c3.metric("Convexity", f"{a.convexity:.4f}")
            c4.metric("DV01", f"{a.dv01:.6f}")
            st.caption("Prices are per the face value entered. Clean-price quotes are entered per 100 of face.")

            st.subheader("Price–yield curve")
            lo, hi = max(-0.02, y - 0.04), y + 0.04
            ys = [lo + (hi - lo) * i / 80 for i in range(81)]
            chart = pd.DataFrame({"Yield (%)": [v * 100 for v in ys],
                                  "Clean price": [clean_price_from_yield(bond, settlement, v) for v in ys]})
            st.line_chart(chart, x="Yield (%)", y="Clean price")
            st.caption("The curve is convex and downward-sloping: price falls as yield rises, and falls more slowly at higher yields.")

            if not bond.is_zero_coupon:
                st.subheader("Remaining cash flows")
                idx = bond.current_period_index(settlement)
                rows = []
                periods = bond.schedule[idx:]
                for i, p in enumerate(periods):
                    principal = face if i == len(periods) - 1 else 0.0
                    rows.append({
                        "Accrual start": p.accrual_start, "Coupon date": p.accrual_end,
                        "Payment date": p.payment_date, "Coupon": round(p.amount, 6),
                        "Principal": principal, "Total": round(p.amount + principal, 6),
                    })
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        except (BondValidationError, ValueError) as exc:
            st.error(f"Cannot price this bond: {exc}")

# --------------------------------------------------------------------------- batch
with tab_batch:
    st.subheader("Price a whole file of bonds")
    st.write("Upload a CSV in the same format as `data/bonds.csv`, or use the sample file. "
             "Invalid rows are reported with a reason instead of stopping the batch.")
    uploaded = st.file_uploader("Bonds CSV", type="csv")
    if uploaded is not None:
        import csv
        text = io.StringIO(uploaded.getvalue().decode("utf-8-sig"))
        rows = [r for r in csv.DictReader(text) if any((v or "").strip() for v in r.values())]
        source = uploaded.name
    else:
        rows = read_csv(DATA / "bonds.csv")
        source = "sample data/bonds.csv"
    results = price_batch(rows, calendar, curve)
    ok = sum(r["status"] == "OK" for r in results)
    st.success(f"{source}: {ok} of {len(results)} bonds priced, {len(results) - ok} rejected with a reason")
    df = pd.DataFrame(results, columns=OUTPUT_FIELDS)
    st.dataframe(df, hide_index=True, width="stretch")
    st.download_button("Download results.csv", df.to_csv(index=False).encode(), "results.csv", "text/csv")
    with st.expander("Sample input file"):
        st.code((DATA / "bonds.csv").read_text(), language="text")

# --------------------------------------------------------------------------- demand
with tab_demand:
    st.subheader("Price elasticity of demand")
    st.write("Fits ln(Quantity) = a + e·ln(Price) on trade prints, then estimates the price at which a larger "
             "sale would clear: P(Q) = P₀·(Q/Q₀)^(1/e).")
    trades = read_csv(DATA / "trades.csv")
    bond_rows = {r["bond_id"]: r for r in read_csv(DATA / "bonds.csv")}
    choice = st.selectbox("Bond", sorted({t["bond_id"] for t in trades}))
    sel = [t for t in trades if t["bond_id"] == choice]
    prices = [float(t["price"]) for t in sel]
    qty = [float(t["quantity"]) for t in sel]
    est = estimate_elasticity(prices, qty)
    c1, c2, c3 = st.columns(3)
    c1.metric("Elasticity", f"{est.elasticity:.2f}")
    c2.metric("Std error", f"{est.std_error:.2f}")
    c3.metric("R²", f"{est.r_squared:.3f}")
    st.scatter_chart(pd.DataFrame({"Price": prices, "Quantity": qty}), x="Price", y="Quantity")

    import math
    p0 = sum(prices) / len(prices)
    q0 = math.exp(est.intercept + est.elasticity * math.log(p0))
    mult = st.slider("Sell this many times the usual size", 1.0, 10.0, 2.0, 0.5)
    if est.elasticity < 0:
        p = clearing_price(p0, q0, q0 * mult, est.elasticity)
        row = bond_rows[choice]
        b = Bond(bond_id=choice, issue_date=date.fromisoformat(row["issue_date"]),
                 maturity_date=date.fromisoformat(row["maturity_date"]), coupon_rate=float(row["coupon_rate"]),
                 frequency=int(row["frequency"]), day_count=DayCount.parse(row["day_count"]), calendar=calendar)
        y = yield_from_clean_price(b, date.fromisoformat(row["settlement_date"]), p)
        st.info(f"Selling {mult:g}× the usual size (~{q0 * mult:,.0f}) clears at about **{p:.4f}** "
                f"(yield **{y * 100:.3f}%**), versus {p0:.4f} at normal size.")
    else:
        st.warning("Demand is not downward-sloping for this bond, so no clearing price is estimated.")

st.divider()
st.caption("Engine: pure Python standard library, 104 automated tests, deterministic output. "
           "Source: see the GitHub repository README.")
