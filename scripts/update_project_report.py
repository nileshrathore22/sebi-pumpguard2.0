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

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("PUMPGUARD_SOURCE_REPORT", r"F:\Apps\Downloads\Nilesh Rathore Major Project.docx"))
DEST = ROOT / "PumpGuard_Project_Report_Updated.docx"
DB = ROOT / "pumpguard.db"
ASSETS = ROOT / "docs" / "report-assets"
THRESHOLD = 99.0  # Frozen 1% alert-rate budget in the report configuration.

REPORT_STOCKS = ["VEDL", "ONGC", "GROWW", "BHEL", "SUZLON", "TMPV", "SBIN", "ITC", "ADANIPORTS", "BPCL"]
NAMES = {"VEDL": "Vedanta", "ONGC": "ONGC", "GROWW": "Groww", "BHEL": "BHEL",
         "SUZLON": "Suzlon", "TMPV": "Tata Motors", "SBIN": "SBI", "ITC": "ITC",
         "ADANIPORTS": "Adani Ports", "BPCL": "BPCL"}


def table_data(connection):
    result = {}
    for symbol, scored, flagged, peak, peak_date in connection.execute(
        "select symbol, count(*), sum(case when score >= ? then 1 else 0 end), max(score), "
        "(select date from anomaly_scores x where x.symbol=a.symbol order by score desc,date limit 1) "
        "from anomaly_scores a group by symbol", (THRESHOLD,)
    ):
        result[symbol] = {"scored": scored, "flagged": flagged or 0, "peak": peak, "peak_date": peak_date}
    prices = dict(connection.execute("select symbol,count(*) from price_history group by symbol").fetchall())
    spans = dict(connection.execute("select symbol,min(date)||' to '||max(date) from price_history group by symbol").fetchall())
    latest = {symbol: {"score": score, "date": scored_date} for symbol, score, scored_date in connection.execute(
        "select a.symbol,a.score,a.date from anomaly_scores a where a.date=(select max(x.date) from anomaly_scores x where x.symbol=a.symbol)"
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
    fig.text(.05, .02, "Yahoo Finance daily feed · scores are anomaly signals, not advice or evidence of wrongdoing. Case metrics are withheld until verification.", color="#526075", fontsize=9)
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
    config = {"model_version": "iforest-walk-forward-v1", "seed": 42, "min_history": 60,
              "alert_rate_budget": 0.01, "score_threshold": THRESHOLD, "data_start": "2018-01-01",
              "source": "Yahoo Finance yfinance", "last_pipeline_status": run[0] if run else "not run"}
    config_hash = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]
    figure = make_figure(scores, latest_scores, scored_total, flagged_total, score_symbols, date_span)

    doc = Document(SOURCE)
    # Provider-versus-order reconciliation and case coverage were not rerun because case OHLCV is unavailable.
    if len(doc.tables) > 18:
        reconciliation = doc.tables[17]
        for row in reconciliation.rows[1:]:
            for i in (3, 4, 5):
                row.cells[i].text = "Not reproduced in this run"
        coverage = doc.tables[18]
        for row in coverage.rows[1:]:
            row.cells[1].text = "Not verified in this run"
            for i in range(2, len(row.cells)):
                row.cells[i].text = "N/A — case price data unavailable"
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
    # Case-level score rows from the source document were not reproduced in this data run.
    if len(doc.tables) > 20:
        case_results = doc.tables[20]
        for row in case_results.rows[1:]:
            row.cells[3].text = "Not available"
            row.cells[4].text = "Not evaluated; benchmark price data unavailable"
    # The implementation delivered test code, but this session did not execute the test suite.
    if len(doc.tables) > 24:
        test_table = doc.tables[24]
        for row in test_table.rows:
            if row.cells[0].text.strip():
                row.cells[2].text = "Not run in this implementation session"

    # Do not preserve unreproduced enforcement-case metrics as if this run measured them.
    if len(doc.tables) > 21:
        benchmark = doc.tables[21]
        for row in benchmark.rows[1:]:
            row.cells[1].text = "Not available"
            row.cells[2].text = "Not available"
            row.cells[3].text = "Not available"
            row.cells[4].text = "Not available"
            row.cells[5].text = "Not available"
            row.cells[6].text = "Not available"
        if len(benchmark.rows) > 1:
            benchmark.rows[1].cells[0].text = "All comparators"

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
            paragraphs[abstract_index + 2].text = ("This pipeline run did not reproduce the report's SEBI-case performance results: none of the benchmark case price series "
                "was available from the fetched provider data, and the case records remain unverified. Therefore no precision, recall, F1-score, confidence interval, "
                "or false-alarm claim is presented as a measured benchmark result in this updated copy. The original report's benchmark numbers are not carried forward as verified findings.")
            if keyword_index > abstract_index + 3:
                paragraphs[abstract_index + 3].text = "PumpGuard is an educational research tool; scores are anomaly signals, not investment advice or accusations."

    # Add a clearly dated implementation addendum immediately before the certificate.
    certificate = next((p for p in doc.paragraphs if p.text.strip() == "CERTIFICATE"), None)
    if certificate:
        title = insert_before(certificate, "IMPLEMENTATION ADDENDUM · 06 DECEMBER 2026")
        title.style = "Heading 1"
        title.paragraph_format.page_break_before = True
        p = insert_before(certificate,
            f"The repository implementation was built from the report specification and executed against Yahoo Finance daily data. "
            f"Pipeline status: {run[0] if run else 'not run'}; {len(score_symbols)} of 10 report-universe stocks produced scores; "
            f"{scored_total:,} stock-days were scored; {flagged_total:,} met the predeclared 99-point review threshold (1% alert-rate budget). "
            f"Stored market data spans {date_span or 'no available dates'}. Configuration hash: {config_hash}.")
        p.paragraph_format.space_after = Pt(6)
        p = insert_before(certificate,
            "Interpretation of the existing experiment narrative: any benchmark performance values in the original Chapter 6 text that differ from the updated tables were not reproduced by this implementation run and remain unverified report-draft claims. Use the updated availability results for this implementation snapshot.")
        p.paragraph_format.space_after = Pt(6)
        p = insert_before(certificate,
            "Benchmark limitation: the three SEBI case symbols did not produce usable daily rows from the selected feed during this run. "
            "The benchmark records remain unverified, no matched controls were loaded, and the case-level metrics in this updated copy are marked unavailable. "
            "The results are provider-coverage measurements, not evidence of detection performance.")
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
        f"{len(score_symbols)} of 10 universe symbols scored; {scored_total:,} stock-days; {flagged_total:,} days at score ≥99; "
        f"SEBI case metrics unavailable (case data not loaded or verified). |\n\n"
        "Scores use the selected provider feed and are not exchange-certified. The case benchmark and matched controls remain unverified. "
        "Only append experiments after recording source retrieval date, universe, exclusions, reconciliation, frozen alert budget, model version, seed, and configuration hash.\n",
        encoding="utf-8")
    print(json.dumps({"report": str(DEST), "figure": str(figure), "configuration_hash": config_hash,
                      "universe_scored": len(score_symbols), "stock_days": scored_total,
                      "flagged_days": flagged_total, "pipeline_status": run[0] if run else "not run",
                      "failed_symbols": [x["symbol"] for x in failures]}, indent=2))


if __name__ == "__main__":
    main()
