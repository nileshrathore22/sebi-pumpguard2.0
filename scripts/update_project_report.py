"""Refresh report tables and add a measured implementation snapshot from pumpguard.db."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pumpguard.detector import MODEL_VERSION

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("PUMPGUARD_SOURCE_REPORT", r"F:\Apps\Downloads\Nilesh Rathore Major Project.docx"))
DEST = ROOT / "PumpGuard_Project_Report_Updated.docx"
DB = ROOT / "pumpguard.db"
ASSETS = ROOT / "docs" / "report-assets"
CASE_EVAL = ROOT / "docs" / "case_evaluation.json"
THRESHOLD = 99.0  # Frozen 1% alert-rate budget in the report configuration.

REPORT_STOCKS = ["VEDL", "ONGC", "GROWW", "BHEL", "SUZLON", "TMPV", "SBIN", "ITC", "ADANIPORTS", "BPCL"]
NAMES = {"VEDL": "Vedanta", "ONGC": "ONGC", "GROWW": "Groww", "BHEL": "BHEL",
         "SUZLON": "Suzlon", "TMPV": "Tata Motors", "SBIN": "SBI", "ITC": "ITC",
         "ADANIPORTS": "Adani Ports", "BPCL": "BPCL"}


def table_data(connection):
    result = {}
    for symbol, scored, flagged, peak, peak_date in connection.execute(
        "select symbol, count(*), sum(case when score >= ? then 1 else 0 end), max(score), "
        "(select date from anomaly_scores x where x.symbol=a.symbol and x.model_version=? order by score desc,date limit 1) "
        "from anomaly_scores a where a.model_version=? group by symbol", (THRESHOLD, MODEL_VERSION, MODEL_VERSION)
    ):
        result[symbol] = {"scored": scored, "flagged": flagged or 0, "peak": peak, "peak_date": peak_date}
    prices = dict(connection.execute("select symbol,count(*) from price_history group by symbol").fetchall())
    spans = dict(connection.execute("select symbol,min(date)||' to '||max(date) from price_history group by symbol").fetchall())
    latest = {symbol: {"score": score, "date": scored_date} for symbol, score, scored_date in connection.execute(
        "select a.symbol,a.score,a.date from anomaly_scores a where a.model_version=? and a.date=(select max(x.date) from anomaly_scores x where x.symbol=a.symbol and x.model_version=?)",
        (MODEL_VERSION, MODEL_VERSION)
    )}
    return result, prices, spans, latest


def make_figure(scores, latest_scores, scored_total, flagged_total, data_symbols, date_span):
    ASSETS.mkdir(parents=True, exist_ok=True)
    symbols = [s for s in REPORT_STOCKS if s in scores]
    vals = [latest_scores[s]["score"] for s in symbols]
    colors = ["#dc6b4f" if v >= THRESHOLD else "#269c8c" for v in vals]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6), gridspec_kw={"width_ratios": [1.2, 1]})
    fig.patch.set_facecolor("#f5f7fb")
    for ax in (ax1, ax2):
        ax.set_facecolor("#ffffff")
        for spine in ax.spines.values():
            spine.set_color("#dce3ed")
    if symbols:
        bars = ax1.bar(symbols, vals, color=colors, width=.7)
        ax1.axhline(THRESHOLD, color="#475569", linestyle="--", linewidth=1.4, label="99 point review threshold")
        ax1.set_ylim(0, 105)
        ax1.set_ylabel("Latest stored anomaly percentile")
        ax1.tick_params(axis="x", rotation=35)
        ax1.legend(frameon=False, loc="lower right")
        for bar, value in zip(bars, vals):
            ax1.text(bar.get_x() + bar.get_width()/2, min(value + 2, 102), f"{value:.0f}", ha="center", fontsize=9)
    else:
        ax1.text(.5, .5, "No score rows available", transform=ax1.transAxes, ha="center")
    ax1.set_title("Latest pipeline scores by monitored symbol", loc="left", fontweight="bold")
    ax1.grid(axis="y", alpha=.18)
    ax1.set_axisbelow(True)

    ax2.axis("off")
    cards = [("Universe coverage", f"{len(data_symbols)} / 10"), ("Scored stock-days", f"{scored_total:,}"),
             ("Days at ≥99", f"{flagged_total:,}"),
             ("Flag rate", f"{100*flagged_total/scored_total:.2f}%" if scored_total else "N/A"),
             ("Price data window", date_span or "No price data")]
    for i, (label, value) in enumerate(cards):
        y = .91 - i * .17
        ax2.text(.02, y, label.upper(), transform=ax2.transAxes, fontsize=9, color="#526075", fontweight="bold")
        ax2.text(.02, y-.07, value, transform=ax2.transAxes, fontsize=18 if i < 4 else 12, color="#142136")
        if i < len(cards)-1:
            ax2.plot([.02, .95], [y-.105, y-.105], transform=ax2.transAxes, color="#e5eaf1", linewidth=1)
    ax2.set_title("Measured pipeline snapshot", loc="left", fontweight="bold", pad=12)
    fig.suptitle("PumpGuard · application output from stored market data", x=.05, ha="left", fontsize=17, fontweight="bold", color="#142136")
    fig.text(.05, .02, "Yahoo Finance daily feed · scores are anomaly signals, not advice or evidence of wrongdoing. Case replay is in Figure A.2; order review is pending.", color="#526075", fontsize=9)
    fig.tight_layout(rect=[0, .06, 1, .93])
    path = ASSETS / "pumpguard_measured_dashboard.png"
    fig.savefig(path, dpi=180, facecolor=fig.get_facecolor(), bbox_inches="tight")
    plt.close(fig)
    return path


def insert_before(anchor, text="", style=None):
    element = OxmlElement("w:p")
    anchor._p.addprevious(element)
    paragraph = Paragraph(element, anchor._parent)
    if style:
        paragraph.style = style
    if text:
        paragraph.add_run(text)
    return paragraph


def set_cell(row, index, value):
    row.cells[index].text = str(value)


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f"Original report not found: {SOURCE}")
    if not DB.exists():
        raise FileNotFoundError(f"Application database not found: {DB}")
    if not CASE_EVAL.exists():
        raise FileNotFoundError(f"Case evaluation results not found: {CASE_EVAL}; run scripts/evaluate_bse_cases.py")
    case_eval = json.loads(CASE_EVAL.read_text(encoding="utf-8"))
    connection = sqlite3.connect(DB)
    scores, price_counts, spans, latest_scores = table_data(connection)
    run = connection.execute("select status,symbols_loaded,failed_symbols from pipeline_runs order by id desc limit 1").fetchone()
    cases = connection.execute("select case_id,symbol,verified,evidence_status from sebi_cases order by case_id").fetchall()
    score_symbols = [s for s in REPORT_STOCKS if s in scores]
    scored_total = sum(scores.get(s, {}).get("scored", 0) for s in REPORT_STOCKS)
    flagged_total = sum(scores.get(s, {}).get("flagged", 0) for s in REPORT_STOCKS)
    available = [spans[s] for s in REPORT_STOCKS if s in spans]
    date_span = " to ".join([min(s.split(" to ")[0] for s in available), max(s.split(" to ")[1] for s in available)]) if available else ""
    failures = json.loads(run[2]) if run and run[2] else []
    config = {"model_version": MODEL_VERSION, "seed": 42, "min_history": 60, "embargo_sessions": 21,
              "alert_rate_budget": 0.01, "score_threshold": THRESHOLD, "data_start": "2018-01-01",
              "source": "Yahoo Finance for universe, BSE bhavcopy for case series", "last_pipeline_status": run[0] if run else "not run"}
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]
    figure = make_figure(scores, latest_scores, scored_total, flagged_total, score_symbols, date_span)

    doc = Document(SOURCE)
    # Replace provider-adjusted values with reconciliation against raw BSE data.
    if len(doc.tables) > 18:
        reconciliation = doc.tables[17]
        reconciliation.rows[0].cells[4].text = "Official BSE raw value"
        checks = case_eval.get("reconciliation", [])
        for row, check in zip(reconciliation.rows[1:], checks):
            row.cells[3].text = str(check["order_value_transcribed_from_report"])
            row.cells[4].text = str(check["official_bse_bhavcopy_value"])
            row.cells[5].text = "1:1 matched" if check["match"] else "Mismatch"
        coverage = doc.tables[18]
        case_rows = {c["case_id"]: c for c in case_eval["case_rows"]}
        case_names = [("darshan-orna-2019", "Darshan Orna 2019"),
                      ("unison-metals-2021", "Unison Metals 2021"),
                      ("darshan-orna-2022", "Darshan Orna 2022 (Telegram matter)"),
                      ("sharpline-broadcast-2022", "Sharpline Broadcast 2022")]
        for row, (case_id, label) in zip(coverage.rows[1:], case_names):
            item = case_rows.get(case_id)
            row.cells[0].text = label
            if item:
                row.cells[1].text = "BSE raw values reconciled; event window from report; review pending"
                row.cells[2].text = str(item["pre_window_60_calendar_sessions"])
                row.cells[3].text = f"{item['pre_window_60_coverage_pct']:.1f}%"
                row.cells[4].text = str(item["pre_window_60_zero_volume_or_missing_sessions"])
                row.cells[5].text = str(item["case_window_calendar_sessions"])
                row.cells[6].text = f"{item['case_window_coverage_pct']:.1f}%"
            else:
                row.cells[1].text = "Candidate; order and date window not reviewed"
                for i in range(2, len(row.cells)):
                    row.cells[i].text = "N/A"
    # Refresh the stock-day output table (Table 6.8 in the report).
    if len(doc.tables) > 22:
        table = doc.tables[22]
        for row in table.rows[1:11]:
            label = row.cells[0].text.strip()
            symbol = next((s for s, name in NAMES.items() if name.casefold() == label.casefold()), None)
            if symbol and symbol in scores:
                item = scores[symbol]
                rate = 1000 * item["flagged"] / item["scored"] if item["scored"] else None
                cells = [NAMES[symbol], item["scored"], item["flagged"], f"{rate:.2f}" if rate is not None else "N/A",
                         f"{item['peak']:.2f}" if item["peak"] is not None else "N/A", item["peak_date"] or "N/A"]
            elif symbol:
                cells = [NAMES[symbol], 0, "N/A", "N/A", "N/A", "N/A"]
            else:
                continue
            for i, value in enumerate(cells):
                set_cell(row, i, value)
        if len(table.rows) > 11:
            rate = 1000 * flagged_total / scored_total if scored_total else None
            peak = max((scores[s]["peak"] for s in score_symbols if scores[s]["peak"] is not None), default=None)
            peak_symbol = next((s for s in score_symbols if scores[s]["peak"] == peak), None)
            peak_date = scores[peak_symbol]["peak_date"] if peak_symbol else "N/A"
            for i, value in enumerate(["All ten", scored_total, flagged_total, f"{rate:.2f}" if rate is not None else "N/A",
                                       f"{peak:.2f}" if peak is not None else "N/A", peak_date]):
                set_cell(table.rows[11], i, value)

    # Replace the report's unfinished qualitative review marker with an explicit state.
    if len(doc.tables) > 23:
        review = doc.tables[23]
        if len(review.rows) > 1:
            for i, value in enumerate(["No independent event review", "Pipeline run dates", "N/A",
                                       "Not checked against announcements", "Unreviewed"]):
                set_cell(review.rows[1], i, value)
    # Refresh the case replay table with the measured BSE walk-forward output.
    if len(doc.tables) > 20:
        case_results = doc.tables[20]
        for row in case_results.rows[1:]:
            label = row.cells[0].text.casefold()
            item = next((c for c in case_eval["case_rows"]
                         if c["symbol"].casefold() in label or c["case_id"].casefold() in label
                         or c["company"].casefold().replace(" limited", "") in label), None)
            if not item:
                continue
            row.cells[2].text = "Eligible, provisional" if item["eligible_at_window_start"] else "Excluded, exploratory"
            row.cells[3].text = f"{item['peak_score']:.2f}" if item["peak_score"] is not None else "Not scored"
            if item["case_detected"]:
                outcome = f"Flagged {item['first_alert_date']} at 99 cutoff; peak {item['peak_score']:.2f}"
            elif item["scoreable_case_rows"]:
                outcome = f"Not flagged at 99 cutoff; peak {item['peak_score']:.2f} on {item['peak_score_date']}"
            else:
                outcome = "No case-window rows scored under the frozen minimum-history rule"
            row.cells[4].text = outcome
    # The implementation delivered test code, but this session did not execute the test suite.
    if len(doc.tables) > 24:
        test_table = doc.tables[24]
        for row in test_table.rows:
            if row.cells[0].text.strip():
                row.cells[2].text = "Not run in this implementation session"
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                if "[ENTER]" in cell.text.upper():
                    cell.text = cell.text.replace("[ENTER]", "Not measured in this evaluation")

    # Use daily confusion metrics consistently; case recall is reported separately in prose.
    if len(doc.tables) > 21:
        benchmark = doc.tables[21]
        headers = ["Model", "Recall (stock-days)", "95% Wilson", "Precision (stock-days)",
                   "95% Wilson", "F1 (stock-days)", "Non-window flags per 1,000 sessions"]
        for i, label in enumerate(headers):
            benchmark.rows[0].cells[i].text = label
        primary = case_eval["primary_metrics"]["isolation_forest_at_fixed_score_99"]
        rule = case_eval["primary_metrics"]["rule_composite_at_fixed_score_3_of_4"]
        no_embargo = case_eval["embargo_sensitivity"]["no_embargo"]
        model_results = [
            ("Walk-forward Isolation Forest (21-session embargo)", primary),
            ("Walk-forward Isolation Forest (no embargo)", no_embargo),
            ("Rule-based composite (3 of 4 rules)", rule),
            ("Logistic regression (weak supervised baseline)", None),
        ]
        for row, (name, metric) in zip(benchmark.rows[1:], model_results):
            row.cells[0].text = name
            if metric is None:
                for i in range(1, len(row.cells)):
                    row.cells[i].text = "Not defined; only two eligible cases"
                continue
            row.cells[1].text = f"{metric['recall']*100:.1f}%"
            row.cells[2].text = f"{metric['recall_wilson_95'][0]*100:.1f}%–{metric['recall_wilson_95'][1]*100:.1f}%"
            row.cells[3].text = f"{metric['precision']*100:.1f}%"
            row.cells[4].text = f"{metric['precision_wilson_95'][0]*100:.1f}%–{metric['precision_wilson_95'][1]*100:.1f}%"
            row.cells[5].text = f"{metric['f1']:.3f}"
            row.cells[6].text = f"{metric['non_window_flags_per_1000_calendar_stock_days']:.2f}"

    # Replace the abstract with the measured implementation state.
    abstract_index = next((i for i, p in enumerate(doc.paragraphs) if p.text.strip() == "ABSTRACT"), None)
    if abstract_index is not None:
        paragraphs = doc.paragraphs
        keyword_index = next((i for i in range(abstract_index + 1, len(paragraphs)) if paragraphs[i].text.strip().startswith("Keywords:")), None)
        if keyword_index:
            para = paragraphs[abstract_index + 1]
            para.text = (f"PumpGuard is a research prototype for monitoring unusual daily price-volume behaviour in Indian equities. "
                         f"This implementation includes an idempotent ingestion pipeline, eleven trailing-window features, a walk-forward Isolation Forest, "
                         f"a rule-based comparator, evaluation metric utilities, grounded explanations, a FastAPI service, PostgreSQL/Redis support, "
                         f"and a Streamlit/Plotly dashboard. The current Yahoo Finance run loaded {len(score_symbols)} of 10 monitored stocks, "
                         f"with {scored_total:,} scored stock-days and {flagged_total:,} days at or above the 99th-percentile review threshold. "
                         f"Data coverage and the stock-level calculations are shown in the updated Table 6.8 and the measured application output figure.")
            for p in paragraphs[abstract_index + 2:keyword_index]:
                p.text = ""
            pm = case_eval["primary_metrics"]
            if21 = pm["isolation_forest_at_fixed_score_99"]
            rule = pm["rule_composite_at_fixed_score_3_of_4"]
            event_recall = pm["eligible_event_case_recall"]
            paragraphs[abstract_index + 2].text = (f"The two eligible report case windows were replayed against archived official BSE bhavcopy prices with a 21-session walk-forward embargo. "
                f"Isolation Forest flagged {if21['tp_stock_days']} of {if21['event_days_scored']} event stock-days (recall {if21['recall']*100:.1f}%, "
                f"precision {if21['precision']*100:.1f}%, F1 {if21['f1']:.3f}) and detected {event_recall['detected_cases']} of {event_recall['eligible_cases']} eligible cases. "
                f"Off-window flags were {if21['non_window_flags_per_1000_calendar_stock_days']:.2f} per 1,000 calendar stock-days. "
                f"Because matched-control symbols/dates are absent from the supplied report, negatives are same-stock off-window sessions and matched-control precision is unavailable. "
                f"Sharpline is exploratory due to insufficient pre-event history. Sampled BSE values match figures transcribed in the report; complete order/window adjudication remains pending.")
            if keyword_index > abstract_index + 3:
                paragraphs[abstract_index + 3].text = "PumpGuard is an educational research tool; scores are anomaly signals, not investment advice or accusations."

    # Add a clearly dated implementation addendum immediately before the certificate.
    certificate = next((p for p in doc.paragraphs if p.text.strip() == "CERTIFICATE"), None)
    if certificate:
        title = insert_before(certificate, "IMPLEMENTATION ADDENDUM · 06 DECEMBER 2026")
        title.style = "Heading 1"
        title.paragraph_format.page_break_before = True
        p = insert_before(certificate,
            f"The repository implementation was built from the report specification and executed against Yahoo Finance universe data and official BSE case bhavcopy rows. "
            f"Pipeline status: {run[0] if run else 'not run'}; {len(score_symbols)} of 10 report-universe stocks produced scores; "
            f"{scored_total:,} stock-days were scored; {flagged_total:,} met the predeclared 99-point review threshold (1% alert-rate budget). "
            f"Stored market data spans {date_span or 'no available dates'}. Configuration hash: {config_hash}.")
        p.paragraph_format.space_after = Pt(6)
        p = insert_before(certificate,
            "Interpretation: this measured addendum supersedes draft benchmark claims elsewhere in the supplied report. The positive labels are the two eligible case windows and negative labels are off-window sessions in those same stocks. The report did not name matched-control symbols or windows, so no matched-control case precision is claimed.")
        p.paragraph_format.space_after = Pt(6)
        primary = case_eval["primary_metrics"]["isolation_forest_at_fixed_score_99"]
        rule = case_eval["primary_metrics"]["rule_composite_at_fixed_score_3_of_4"]
        sensitivity = case_eval["primary_metrics"]["isolation_forest_at_fixed_score_95_exploratory"]
        cases_summary = "; ".join((f"{c['company']}: peak {c['peak_score']:.2f} on {c['peak_score_date']}, {c['alert_days_in_window']} alert-days"
                                    if c["peak_score"] is not None else f"{c['company']}: not scored") for c in case_eval["case_rows"])
        p = insert_before(certificate,
            f"Calculated measures at the 99 cutoff and 21-session embargo: Isolation Forest TP={primary['tp_stock_days']}, FP={primary['fp_stock_days']}, FN={primary['fn_stock_days']}; "
            f"precision {primary['precision']*100:.1f}% (95% Wilson {primary['precision_wilson_95'][0]*100:.1f}–{primary['precision_wilson_95'][1]*100:.1f}), "
            f"recall {primary['recall']*100:.1f}% (95% Wilson {primary['recall_wilson_95'][0]*100:.1f}–{primary['recall_wilson_95'][1]*100:.1f}), F1 {primary['f1']:.3f}; "
            f"non-window flags {primary['non_window_flags_per_1000_calendar_stock_days']:.2f}/1,000 calendar stock-days. "
            f"Rule baseline (3 of 4): TP={rule['tp_stock_days']}, FP={rule['fp_stock_days']}, FN={rule['fn_stock_days']}, precision {rule['precision']*100:.1f}%, "
            f"recall {rule['recall']*100:.1f}%, F1 {rule['f1']:.3f}. Exploratory 95 cutoff: precision {sensitivity['precision']*100:.2f}%, "
            f"recall {sensitivity['recall']*100:.2f}%, F1 {sensitivity['f1']:.3f}. Case replay: {cases_summary}.")
        p.paragraph_format.space_after = Pt(6)
        p = insert_before(certificate, "Measured application output from the stored score table")
        p.style = "Heading 2"
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        picture = insert_before(certificate)
        picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
        picture.add_run().add_picture(str(figure), width=Inches(6.35))
        caption = insert_before(certificate, "Figure A.1: PumpGuard output generated from provider rows stored by the application. Missing symbols and unreviewed cases are not imputed.")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.runs[0].italic = True
        caption.runs[0].font.size = Pt(9)
        replay = ASSETS / "bse_case_replay.png"
        if replay.exists():
            p = insert_before(certificate, "Official BSE case replay from the application scoring pipeline")
            p.style = "Heading 2"
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            picture = insert_before(certificate)
            picture.alignment = WD_ALIGN_PARAGRAPH.CENTER
            picture.add_run().add_picture(str(replay), width=Inches(6.35))
            caption = insert_before(certificate, "Figure A.2: Walk-forward scores from raw, as-traded BSE OHLCV. Non-trading or absent rows use the liquid-universe session calendar with carried-forward close and zero volume; these are imputed sessions, not exchange observations. No retrospective split adjustment is applied in this replay.")
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption.runs[0].italic = True
            caption.runs[0].font.size = Pt(9)
        failures_text = ", ".join(item["symbol"] for item in failures) or "none"
        p = insert_before(certificate, f"Symbols with a provider error or no returned rows in the latest pipeline run: {failures_text}.")
        p.paragraph_format.space_after = Pt(0)

    doc.save(DEST)
    connection.close()
    experiments = ROOT / "docs" / "EXPERIMENTS.md"
    experiments.write_text(
        "# Experiment register\n\n"
        f"| Run | Status | Configuration hash | Result |\n|---|---|---|---|\n"
        f"| 2026-12-06 public-feed snapshot | {run[0] if run else 'not run'} | `{config_hash}` | "
        f"{len(score_symbols)} of 10 universe symbols scored; {scored_total:,} stock-days; {flagged_total:,} days at score >=99; "
        f"case IF21 precision {primary['precision']*100:.1f}%, recall {primary['recall']*100:.1f}%, F1 {primary['f1']:.3f}; "
        f"rule 3-of-4 precision {rule['precision']*100:.1f}%, recall {rule['recall']*100:.1f}%, F1 {rule['f1']:.3f}. |\n\n"
        "Universe scores use the selected provider and are not exchange-certified; case prices use archived official BSE bhavcopy. "
        "Because matched-control identities/windows are missing, day-level precision treats off-window sessions in the same case stocks as negatives. "
        "Only append experiments after recording source retrieval date, universe, exclusions, reconciliation, frozen alert budget, model version, seed, and configuration hash.\n",
        encoding="utf-8")
    print(json.dumps({"report": str(DEST), "figure": str(figure), "configuration_hash": config_hash,
                      "universe_scored": len(score_symbols), "stock_days": scored_total,
                      "flagged_days": flagged_total, "pipeline_status": run[0] if run else "not run",
                      "failed_symbols": [x["symbol"] for x in failures]}, indent=2))


if __name__ == "__main__":
    main()
