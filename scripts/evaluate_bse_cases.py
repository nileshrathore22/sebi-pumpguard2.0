"""Score the report's case windows from locally saved official BSE bhavcopy rows."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from pumpguard.detector import MODEL_VERSION, rule_score, score_walk_forward
from pumpguard.evaluation import wilson_interval
from pumpguard.features import build_features
from pumpguard.universe import CASES

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "bhavcopy" / "bse_case_history.csv"
OUTPUT = ROOT / "docs" / "case_evaluation.json"
FIGURE = ROOT / "docs" / "report-assets" / "bse_case_replay.png"
PRIMARY_CASES = {"darshan-orna-2019", "unison-metals-2021"}
SCORE_CUTOFF = 99.0
RULE_CUTOFF = 3


def metrics(y_true: pd.Series, y_pred: pd.Series) -> dict:
    tp = int((y_true & y_pred).sum())
    fp = int((~y_true & y_pred).sum())
    fn = int((y_true & ~y_pred).sum())
    positive_days = tp + fn
    noncase_days = int((~y_true).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / positive_days if positive_days else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tp_stock_days": tp, "fp_stock_days": fp, "fn_stock_days": fn,
        "precision": precision, "precision_wilson_95": wilson_interval(tp, tp + fp),
        "recall": recall, "recall_wilson_95": wilson_interval(tp, positive_days),
        "f1": f1, "event_days_scored": positive_days,
        "non_event_stock_days_scored": noncase_days,
        "non_window_flags_per_1000_calendar_stock_days": fp * 1000 / noncase_days if noncase_days else None,
        "daily_stock_days": len(y_true),
    }


def score_case(case: dict, prices: pd.DataFrame, calendar: pd.DatetimeIndex, embargo: int,
               precomputed: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    symbol = case["symbol"]
    observed = prices.loc[prices.symbol == symbol, ["date", "open", "high", "low", "close", "volume"]].copy()
    observed["date"] = pd.to_datetime(observed["date"])
    first, last = observed.date.min(), observed.date.max()
    sessions = calendar[(calendar >= first) & (calendar <= last)]
    session_dates = pd.DatetimeIndex(sorted(set(sessions).union(observed.date)))
    frame = observed.set_index("date").reindex(session_dates)
    frame["close"] = frame["close"].ffill()
    for column in ("open", "high", "low"):
        frame[column] = frame[column].fillna(frame["close"])
    frame["volume"] = frame["volume"].fillna(0)
    frame = frame.rename_axis("date").reset_index()
    feature_frame = build_features(frame, min_history=60)
    scores = precomputed if precomputed is not None else score_walk_forward(
        feature_frame, seed=42, min_train=60, train_window=504, calibration_window=1000, embargo=embargo)
    if scores.empty:
        score_frame = pd.DataFrame(columns=["date", "score", "raw_score", "rule_score"])
    else:
        score_frame = scores.merge(feature_frame[["date", "volume_z20", "return_5", "turnover_spike", "range_expansion"]],
                                   on="date", how="left")
        score_frame["rule_score"] = rule_score(score_frame)
        score_frame["case_id"] = case["case_id"]
        score_frame["symbol"] = symbol
    start, end = pd.Timestamp(case["window_start"]), pd.Timestamp(case["window_end"])
    prior_rows = int((observed["date"] < start).sum())
    prior_sessions = int(((calendar >= first) & (calendar < start)).sum())
    event_rows = score_frame.loc[score_frame.date.between(start, end)] if not score_frame.empty else score_frame
    hit = event_rows.loc[event_rows.score >= SCORE_CUTOFF] if not event_rows.empty else event_rows
    peak = event_rows.sort_values(["score", "date"], ascending=[False, True]).head(1)
    pre_calendar = calendar[(calendar >= first) & (calendar < start)][-60:]
    event_calendar = calendar[(calendar >= start) & (calendar <= end)]
    observed_dates = set(observed.date)
    pre_observed = int(sum(d in observed_dates for d in pre_calendar))
    event_observed = int(sum(d in observed_dates for d in event_calendar))
    pre_volume = observed.loc[observed.date.isin(pre_calendar), "volume"]
    event_volume = observed.loc[observed.date.isin(event_calendar), "volume"]
    result = {
        "case_id": case["case_id"], "company": case["company"], "symbol": symbol, "window_start": case["window_start"],
        "window_end": case["window_end"], "observed_rows_before_window": prior_rows,
        "calendar_sessions_before_window": prior_sessions,
        "pre_window_60_calendar_sessions": len(pre_calendar),
        "pre_window_60_observed_rows": pre_observed,
        "pre_window_60_coverage_pct": round(100 * pre_observed / len(pre_calendar), 1) if len(pre_calendar) else None,
        "pre_window_60_zero_volume_or_missing_sessions": int(len(pre_calendar) - int((pre_volume > 0).sum())),
        "observed_case_rows": int(((observed.date >= start) & (observed.date <= end)).sum()),
        "case_window_calendar_sessions": len(event_calendar),
        "case_window_observed_rows": event_observed,
        "case_window_coverage_pct": round(100 * event_observed / len(event_calendar), 1) if len(event_calendar) else None,
        "case_window_zero_volume_or_missing_sessions": int(len(event_calendar) - int((event_volume > 0).sum())),
        "scoreable_case_rows": len(event_rows), "eligible_at_window_start": prior_sessions >= 60,
        "peak_score": round(float(peak.iloc[0].score), 2) if not peak.empty else None,
        "peak_score_date": peak.iloc[0].date.date().isoformat() if not peak.empty else None,
        "first_alert_date": hit.date.min().date().isoformat() if not hit.empty else None,
        "alert_days_in_window": len(hit), "case_detected": not hit.empty,
    }
    return score_frame, result


def main() -> None:
    if not DATA.exists():
        raise FileNotFoundError(f"Missing official BSE history: {DATA}; run scripts/fetch_bse_case_history.py")
    prices = pd.read_csv(DATA, dtype={"sc_code": str})
    prices["date"] = pd.to_datetime(prices["date"])
    with sqlite3.connect(ROOT / "pumpguard.db") as connection:
        calendar = pd.to_datetime(pd.read_sql_query(
            "select date from price_history where symbol='VEDL' order by date", connection
        )["date"]).drop_duplicates().sort_values()
        stored_scores = pd.read_sql_query(
            "select date,score,raw_score,symbol from anomaly_scores where model_version=?",
            connection, params=(MODEL_VERSION,))
    stored_scores["date"] = pd.to_datetime(stored_scores["date"])
    data_hash = hashlib.sha256(DATA.read_bytes()).hexdigest()
    scored: dict[int, pd.DataFrame] = {}
    case_results = {}
    for embargo in (21, 0):
        frames, results = [], []
        selected_cases = CASES if embargo == 21 else [c for c in CASES if c["case_id"] in PRIMARY_CASES]
        for case in selected_cases:
            precomputed = None
            if embargo == 21:
                precomputed = stored_scores.loc[stored_scores.symbol == case["symbol"],
                                                ["date", "score", "raw_score"]].copy()
            frame, summary = score_case(case, prices, calendar, embargo, precomputed)
            if not frame.empty:
                frames.append(frame)
            results.append(summary)
        scored[embargo] = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        case_results[embargo] = results

    primary_ids = PRIMARY_CASES
    primary_scores = scored[21].loc[scored[21].case_id.isin(primary_ids)].copy()
    if primary_scores.empty:
        raise RuntimeError("No eligible case scores were produced")
    event_start = {c["case_id"]: pd.Timestamp(c["window_start"]) for c in CASES if c["case_id"] in primary_ids}
    event_end = {c["case_id"]: pd.Timestamp(c["window_end"]) for c in CASES if c["case_id"] in primary_ids}
    labels = pd.Series([event_start[cid] <= d <= event_end[cid]
                        for cid, d in zip(primary_scores.case_id, primary_scores.date)], index=primary_scores.index)
    if_labels = primary_scores.score >= SCORE_CUTOFF
    rule_labels = primary_scores.rule_score >= RULE_CUTOFF
    primary_metrics = {
            "evaluation_unit": "BSE market-session stock-days for the two eligible case stocks; sessions inside each supplied event window are positive and all aligned sessions outside it are negative, including explicitly imputed zero-volume sessions",
        "matched_control_case_precision": "unavailable: the supplied report did not identify matched-control symbols or windows",
        "isolation_forest_at_fixed_score_99": metrics(labels, if_labels),
        "rule_composite_at_fixed_score_3_of_4": metrics(labels, rule_labels),
        "isolation_forest_at_fixed_score_95_exploratory": metrics(labels, primary_scores.score >= 95.0),
        "eligible_event_case_recall": {},
    }
    eligible_results = [x for x in case_results[21] if x["case_id"] in primary_ids]
    event_hits = sum(bool(x["case_detected"]) for x in eligible_results)
    primary_metrics["eligible_event_case_recall"] = {
        "detected_cases": event_hits, "eligible_cases": len(eligible_results),
        "recall": event_hits / len(eligible_results) if eligible_results else None,
        "wilson_95": wilson_interval(event_hits, len(eligible_results)),
    }
    # Measure the same case set with no embargo for the sensitivity comparison.
    no_embargo = scored[0].loc[scored[0].case_id.isin(primary_ids)].copy()
    no_labels = pd.Series([event_start[cid] <= d <= event_end[cid]
                          for cid, d in zip(no_embargo.case_id, no_embargo.date)], index=no_embargo.index)
    embargo_sensitivity = {
        "21_session_embargo": primary_metrics["isolation_forest_at_fixed_score_99"],
        "no_embargo": metrics(no_labels, no_embargo.score >= SCORE_CUTOFF),
    }
    report = {
        "run_date": date.today().isoformat(), "model_version": MODEL_VERSION,
        "data_source": "BSE official equity bhavcopy daily archive; raw, unadjusted OHLCV; market sessions from the liquid-universe date calendar",
        "data_path": "data/bhavcopy/bse_case_history.csv", "data_sha256": data_hash,
        "observed_case_rows_by_symbol": prices.groupby("symbol").size().to_dict(),
        "primary_score_cutoff": SCORE_CUTOFF, "training_embargo_sessions": 21,
        "rule_baseline_cutoff": RULE_CUTOFF,
        "case_rows": case_results[21], "primary_metrics": primary_metrics,
        "embargo_sensitivity": embargo_sensitivity,
        "sharpline_exploratory": next(x for x in case_results[21] if x["case_id"] == "sharpline-broadcast-2022"),
        "scope_note": "Case dates and windows are those transcribed in the supplied report. Case prices were reconciled against the report's stated order values. BSE dates without a scrip row are represented as zero-volume sessions with a carried-forward close, using the liquid-universe market-session calendar. The report does not include matched-control identifiers. Daily precision and false-alert counts treat observations outside the stated event windows as non-event days and must not be represented as regulator-validated pump-and-dump detection performance.",
        "reconciliation": reconcile(prices),
    }
    OUTPUT.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    make_plot(prices, scored[21], case_results[21])
    print(json.dumps({"output": str(OUTPUT), "figure": str(FIGURE), "data_sha256": data_hash,
                      "primary_metrics": primary_metrics,
                      "cases": case_results[21]}, indent=2, default=str))


def make_plot(prices: pd.DataFrame, scores: pd.DataFrame, cases: list[dict]) -> None:
    FIGURE.parent.mkdir(parents=True, exist_ok=True)
    use = [x for x in cases if x["case_id"] in PRIMARY_CASES]
    fig, axes = plt.subplots(len(use), 1, figsize=(11.2, 7.4), constrained_layout=True)
    for ax, case in zip(axes, use):
        s = case["symbol"]
        p = prices.loc[prices.symbol == s].copy()
        p["date"] = pd.to_datetime(p["date"])
        c = scores.loc[scores.symbol == s].copy()
        start, end = pd.Timestamp(case["window_start"]), pd.Timestamp(case["window_end"])
        ax.plot(p.date, p.close, color="#2563eb", linewidth=1.2, label="BSE close, ₹")
        ax.set_ylabel("Close (₹)", color="#2563eb")
        ax.axvspan(start, end, color="#f59e0b", alpha=.16, label="Case window")
        twin = ax.twinx()
        if not c.empty:
            twin.plot(c.date, c.score, color="#b91c1c", linewidth=1.1, label="Anomaly score")
            twin.axhline(SCORE_CUTOFF, color="#7f1d1d", linestyle="--", linewidth=.8)
        twin.set_ylim(0, 105)
        twin.set_ylabel("Anomaly score (0–100)", color="#b91c1c")
        ax.set_title(f"{case['company']} ({s}), score replay with 21-session embargo", loc="left", fontweight="bold")
        ax.grid(alpha=.18)
        ax.set_xlim(start - pd.Timedelta(days=120), end + pd.Timedelta(days=30))
        lines, labels_ = ax.get_legend_handles_labels()
        other, other_labels = twin.get_legend_handles_labels()
        ax.legend(lines + other, labels_ + other_labels, loc="upper left", frameon=False, ncol=3)
    fig.suptitle("PumpGuard case replay, official BSE daily bhavcopy", fontsize=14, fontweight="bold")
    fig.savefig(FIGURE, dpi=180, bbox_inches="tight")
    plt.close(fig)


def reconcile(prices: pd.DataFrame) -> list[dict]:
    expected = [
        ("DARSHANORNA", "2019-01-07", "close", 100.50),
        ("DARSHANORNA", "2019-01-31", "close", 111.60),
        ("DARSHANORNA", "2019-01-07", "volume", 582053),
        ("DARSHANORNA", "2019-01-08", "volume", 413479),
        ("UNISON", "2021-12-31", "close", 53.85),
    ]
    result = []
    for symbol, day, field, expected_value in expected:
        row = prices.loc[(prices.symbol == symbol) & (prices.date == pd.Timestamp(day))]
        value = float(row.iloc[0][field]) if not row.empty else None
        result.append({"symbol": symbol, "date": day, "field": field,
                       "order_value_transcribed_from_report": expected_value,
                       "official_bse_bhavcopy_value": value,
                       "match": value is not None and abs(value - expected_value) < 1e-9})
    return result


if __name__ == "__main__":
    main()
