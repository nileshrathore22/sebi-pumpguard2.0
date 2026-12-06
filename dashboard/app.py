import os

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

API = os.getenv("API_BASE_URL", "http://localhost:8000")
st.set_page_config(page_title="PumpGuard", page_icon="🛡️", layout="wide")
st.markdown("<style>.block-container{padding-top:1.4rem}.hero{padding:1.4rem 1.6rem;border-radius:16px;background:linear-gradient(120deg,#101c32,#123c50);color:white}</style>", unsafe_allow_html=True)
st.markdown("<div class='hero'><h1>🛡️ PumpGuard</h1><p>Market anomaly research for Indian equities</p></div>", unsafe_allow_html=True)
st.warning("Educational research signal only. Not investment advice or an accusation of wrongdoing.")


def get(path):
    response = requests.get(f"{API}{path}", timeout=10)
    response.raise_for_status()
    return response.json()


try:
    stocks = get("/stocks")
except requests.RequestException as exc:
    st.error(f"PumpGuard API is not reachable: {exc}. Start the services with Docker Compose.")
    st.stop()

tab_market, tab_cases, tab_models, tab_admin = st.tabs(["Market monitor", "SEBI case replay", "Model comparison", "Alerts & pipeline"])
with tab_market:
    if not stocks:
        st.info("No stocks are configured yet.")
    else:
        labels = {f"{s['symbol']} · {s['name']}": s["symbol"] for s in stocks}
        selected = st.selectbox("Choose a stock", list(labels))
        symbol = labels[selected]
        try:
            score = get(f"/stocks/{symbol}/score")
            left, right = st.columns([1, 2])
            with left:
                gauge = go.Figure(go.Indicator(mode="gauge+number", value=score["score"], title={"text": "Anomaly risk · 0–100"},
                    gauge={"axis": {"range": [0, 100]}, "bar": {"color": "#24b8a6"}, "steps": [{"range": [0, 90], "color": "#e7f4f1"}, {"range": [90, 99], "color": "#fff1cf"}, {"range": [99, 100], "color": "#ffe0dc"}]}))
                gauge.update_layout(height=250, margin={"t": 45, "b": 10, "l": 20, "r": 20})
                st.plotly_chart(gauge, use_container_width=True)
                st.caption(f"As of {score['as_of_date']} · {score['model_version']}")
                if score["alert"]:
                    st.error("At or above the pre-set 1% alert-rate review threshold.")
                else:
                    st.success("Below the pre-set 1% alert-rate review threshold.")
            with right:
                st.subheader("Why this score")
                st.write(score["explanation"])
                st.markdown("**Top stored factors**")
                st.dataframe(pd.DataFrame(score["top_factors"]), hide_index=True, use_container_width=True)
            history = pd.DataFrame(get(f"/stocks/{symbol}/history"))
            if not history.empty:
                history["date"] = pd.to_datetime(history["date"])
                fig = go.Figure(go.Candlestick(x=history.date, open=history.open, high=history.high, low=history.low, close=history.close, name=symbol))
                fig.update_layout(title=f"{symbol} · adjusted daily prices", xaxis_rangeslider_visible=False, height=430)
                st.plotly_chart(fig, use_container_width=True)
                st.bar_chart(history.set_index("date")["volume"], height=180)
        except requests.HTTPError as exc:
            st.info("Scores appear after the first successful data refresh.")

with tab_cases:
    try:
        result = get("/cases")
        st.subheader("Retrospective case replay")
        st.caption(result["reason"])
        case_rows = result["cases"]
        st.dataframe(pd.DataFrame(case_rows), hide_index=True, use_container_width=True)
        available = [c for c in case_rows if c["scored_days"]]
        if available:
            chosen = st.selectbox("Replay a case", available, format_func=lambda c: f"{c['company']} · {c['window_start']} to {c['window_end']}")
            series = pd.DataFrame(get(f"/stocks/{chosen['symbol']}/history",))
            if not series.empty:
                series["date"] = pd.to_datetime(series.date)
                start, end = pd.to_datetime(chosen["window_start"]), pd.to_datetime(chosen["window_end"])
                series["case_window"] = series.date.between(start, end)
                fig = go.Figure()
                fig.add_trace(go.Scatter(x=series.date, y=series.close, name="Adjusted close", mode="lines"))
                fig.add_vrect(x0=start, x1=end, fillcolor="orange", opacity=0.18, line_width=0, annotation_text="Order window")
                fig.update_layout(title=f"{chosen['company']} · {chosen['channel']}", height=400)
                st.plotly_chart(fig, use_container_width=True)
                scored = series.dropna(subset=["score"])
                if not scored.empty:
                    st.line_chart(scored.set_index("date")["score"], height=220)
                if not chosen["verified"]:
                    st.info("This case is unverified in the supplied report. Its chart is a data-availability view, not a validated benchmark result.")
    except requests.RequestException as exc:
        st.error(f"Could not load cases: {exc}")

with tab_models:
    st.subheader("Surveillance run · current stored data")
    try:
        summary = get("/analytics/summary")
        st.caption(f"Pre-set score threshold {summary['threshold']:.0f} · {summary['alert_rate_budget']:.0%} target alert budget")
        st.dataframe(pd.DataFrame(summary["stocks"]), hide_index=True, use_container_width=True)
        st.metric("Observed flagged days per 1,000 scored stock-days", summary["flagged_days_per_1000"] or "N/A")
        case_results = get("/cases")
        st.subheader("Benchmark comparison")
        st.info(case_results["reason"])
        evaluation = get("/case-evaluation")
        metrics = evaluation["primary_metrics"]
        variants = [
            ("Isolation Forest · 99 cutoff · 21-session embargo", metrics["isolation_forest_at_fixed_score_99"]),
            ("Rule composite · 3 of 4", metrics["rule_composite_at_fixed_score_3_of_4"]),
            ("Isolation Forest · 95 cutoff · exploratory", metrics["isolation_forest_at_fixed_score_95_exploratory"]),
        ]
        rows = []
        for name, result in variants:
            rows.append({"model": name, "precision": f"{result['precision']:.1%}", "recall": f"{result['recall']:.1%}",
                "F1": f"{result['f1']:.3f}", "TP / FP / FN": f"{result['tp_stock_days']} / {result['fp_stock_days']} / {result['fn_stock_days']}",
                "non-window flags / 1k calendar days": f"{result['non_window_flags_per_1000_calendar_stock_days']:.2f}"})
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        st.warning("Provisional replay: positives are report event-window sessions; negatives are same-stock off-window sessions. Missing sessions are imputed as zero-volume calendar days. Matched controls and complete corporate-action review are not available.")
    except requests.RequestException as exc:
        st.error(f"Could not load the surveillance summary: {exc}")

with tab_admin:
    st.subheader("Data pipeline and evaluation")
    st.write("Price series are refreshed by the scheduled worker. Model fitting happens in that worker, never on a dashboard request.")
    st.write("The offline case replay is available for research. Its labels and negative-day assumptions remain provisional until source orders, matched controls, and corporate actions are reviewed.")
    st.code("POST /admin/ingest  (X-Admin-Key required)\nPOST /evaluate/backtest  (X-Admin-Key required)", language="http")
    try:
        st.json(get("/health"))
        st.subheader("Recent alerts")
        st.dataframe(pd.DataFrame(get("/alerts")), hide_index=True, use_container_width=True)
    except requests.RequestException:
        st.caption("API health is unavailable.")
