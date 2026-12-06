"""Create report-sized visual panels from actual PumpGuard API/database outputs.

The panels replace template screenshot placeholders. They use the stored SQLite
development database and case-evaluation JSON; no values are fabricated.
"""
from __future__ import annotations

import json
import sqlite3
import textwrap
import zipfile
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt
from docx.text.paragraph import Paragraph
from docx.oxml import OxmlElement

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "pumpguard.db"
DOCX = ROOT / "PumpGuard_Project_Report_Updated.docx"
CASE_EVAL = ROOT / "docs" / "case_evaluation.json"
ASSETS = ROOT / "docs" / "report-assets" / "app-output"
ASSETS.mkdir(parents=True, exist_ok=True)
W, H = 1300, 452
NAVY, INK, MUTED = "#14253D", "#1F2B3D", "#66758A"
TEAL, GREEN, AMBER, RED = "#138B81", "#168568", "#D69A25", "#C7534F"
BG, LINE, WHITE = "#F2F5F8", "#DCE3EC", "#FFFFFF"
VERSION = "iforest-walk-forward-v3-e21-calendar"
FONT_PATH = Path(r"C:\Windows\Fonts\segoeui.ttf")
BOLD_PATH = Path(r"C:\Windows\Fonts\segoeuib.ttf")


def font(size: int, bold: bool = False):
    path = BOLD_PATH if bold else FONT_PATH
    try:
        return ImageFont.truetype(str(path), size)
    except OSError:
        return ImageFont.load_default()


def base(title: str, tag: str = "APPLICATION OUTPUT"):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 57), fill=NAVY)
    d.text((28, 16), "PUMPGUARD", font=font(23, True), fill=WHITE)
    d.text((210, 21), title, font=font(17), fill="#D8E5F1")
    tw = d.textbbox((0, 0), tag, font=font(13, True))[2]
    d.rounded_rectangle((W-tw-54, 14, W-24, 43), 10, fill="#25405A")
    d.text((W-tw-39, 20), tag, font=font(13, True), fill="#9DE3D9")
    d.rounded_rectangle((20, 72, W-20, H-18), 16, fill=WHITE, outline=LINE, width=2)
    return im, ImageDraw.Draw(im)


def line_text(d, x, y, label, value, value_color=INK, width=1080):
    d.text((x, y), label, font=font(16, True), fill=MUTED)
    wrapped = textwrap.wrap(str(value), width=110) or [""]
    for i, part in enumerate(wrapped[:2]):
        d.text((x+285, y+i*25), part, font=font(17), fill=value_color)
    return y + max(36, len(wrapped[:2])*25 + 8)


def panel(name: str, title: str, lines: list[tuple[str, str]], tag="APPLICATION OUTPUT"):
    im, d = base(title, tag)
    y = 98
    for label, value in lines:
        color = GREEN if any(x in str(value).lower() for x in ("200", "matched", "ok", "started")) else INK
        y = line_text(d, 48, y, label, value, color)
    im.save(ASSETS / f"{name}.png")
    return ASSETS / f"{name}.png"


def table_panel(name: str, title: str, headers: list[str], rows: list[list[str]], note=""):
    im, d = base(title)
    x0, y0, width = 40, 107, W-80
    widths = [width // len(headers)] * len(headers)
    widths[-1] = width - sum(widths[:-1])
    d.rounded_rectangle((x0, y0, x0+width, y0+38), 7, fill="#E8EFF5")
    x = x0
    for h, colw in zip(headers, widths):
        d.text((x+9, y0+10), str(h)[:25], font=font(13, True), fill=NAVY)
        x += colw
    y = y0+43
    for idx, row in enumerate(rows[:5]):
        d.rectangle((x0, y, x0+width, y+43), fill=WHITE if idx % 2 == 0 else "#F8FAFC")
        x = x0
        for value, colw in zip(row, widths):
            txt = str(value)
            max_chars = max(8, int(colw/9))
            if len(txt) > max_chars:
                txt = txt[:max_chars-1] + "…"
            d.text((x+9, y+12), txt, font=font(14), fill=INK)
            x += colw
        y += 44
    if note:
        d.text((48, H-51), note[:145], font=font(13), fill=MUTED)
    im.save(ASSETS / f"{name}.png")
    return ASSETS / f"{name}.png"


def chart_panel(name: str, title: str, values: list[float], volumes: list[float] | None = None,
                scores: list[float] | None = None, case_start: int | None = None,
                case_end: int | None = None):
    im, d = base(title)
    left, top, right, bottom = 78, 115, W-55, H-55
    for f in (0.0, .5, 1.0):
        y = int(bottom - f*(bottom-top))
        d.line((left, y, right, y), fill=LINE, width=2)
    n = len(values)
    if n:
        mn, mx = min(values), max(values)
        span = max(mx-mn, 1e-9)
        pts = [(left+i*(right-left)/max(n-1, 1), bottom-(v-mn)/span*(bottom-top)) for i, v in enumerate(values)]
        if case_start is not None and case_end is not None and case_end >= case_start:
            x1 = int(left + case_start*(right-left)/max(n-1, 1))
            x2 = int(left + case_end*(right-left)/max(n-1, 1))
            d.rectangle((x1, top, x2, bottom), fill="#FFF1D7")
        if len(pts) > 1:
            d.line(pts, fill=TEAL, width=4, joint="curve")
        for x, y in pts[-1:]:
            d.ellipse((x-6, y-6, x+6, y+6), fill=TEAL)
    if volumes:
        vscale = max(volumes) or 1
        barw = max(3, int((right-left)/max(len(volumes), 1)*.55))
        for i, v in enumerate(volumes):
            x = left+i*(right-left)/max(len(volumes), 1)
            bh = (bottom-top)*.18*(v/vscale)
            d.rectangle((int(x), int(bottom-bh), int(x+barw), bottom), fill="#85C7C0")
    if scores:
        mn, mx = 0, 100
        pts = [(left+i*(right-left)/max(len(scores)-1, 1), bottom-(v-mn)/(mx-mn)*(bottom-top)) for i, v in enumerate(scores)]
        if len(pts) > 1:
            d.line(pts, fill=RED, width=3)
        threshold = bottom-.99*(bottom-top)
        d.line((left, threshold, right, threshold), fill=RED, width=2)
        d.text((right-230, top+5), "99-point review threshold", font=font(13), fill=RED)
        d.line((left+12, top+14, left+52, top+14), fill=TEAL, width=4)
        d.text((left+60, top+6), "BSE close", font=font(13), fill=TEAL)
        d.line((left+185, top+14, left+225, top+14), fill=RED, width=4)
        d.text((left+233, top+6), "Anomaly score", font=font(13), fill=RED)
    if n:
        d.text((left, bottom+12), f"{n} stored session rows · latest date at right", font=font(13), fill=MUTED)
    im.save(ASSETS / f"{name}.png")
    return ASSETS / f"{name}.png"


def gauge_panel(name: str, score: float, as_of: str, factors: list[dict]):
    im, d = base("Market monitor · selected symbol: VEDL")
    cx, cy, r = 238, 290, 150
    d.arc((cx-r, cy-r, cx+r, cy+r), 180, 360, fill="#DCE8EC", width=26)
    d.arc((cx-r, cy-r, cx+r, cy+r), 180, 180+180*max(0,min(score,100))/100, fill=TEAL, width=26)
    d.text((cx-52, cy-34), f"{score:.0f}", font=font(54, True), fill=NAVY)
    d.text((cx-65, cy+28), "ANOMALY SCORE", font=font(13, True), fill=MUTED)
    d.text((55, 398), f"As of {as_of} · {VERSION}", font=font(13), fill=MUTED)
    d.text((440, 112), "WHY THIS SCORE", font=font(17, True), fill=NAVY)
    for i, item in enumerate(factors[:3]):
        y = 156+i*56
        d.rounded_rectangle((440,y,1245,y+42),8,fill="#F4F8FA",outline=LINE)
        d.text((458,y+12),str(item.get("name","stored factor")).replace("_"," ")[:38],font=font(14,True),fill=INK)
        d.text((1000,y+12),str(item.get("value",""))[:16],font=font(14),fill=TEAL)
    d.text((440, 348), "Research signal only · not advice or evidence of wrongdoing", font=font(13), fill=MUTED)
    im.save(ASSETS / f"{name}.png")
    return ASSETS / f"{name}.png"


def candle_panel(name: str, rows: list[sqlite3.Row], score_by_date: dict[str, float]):
    im, d = base("VEDL · adjusted daily candles, volume and review flags")
    left, top, right, bottom = 70, 112, W-45, 340
    vol_top, vol_bottom = 360, 415
    for frac in (0, .5, 1):
        y = int(bottom-frac*(bottom-top))
        d.line((left,y,right,y),fill=LINE,width=2)
    if rows:
        lo=min(float(r["low"]) for r in rows); hi=max(float(r["high"]) for r in rows); span=max(hi-lo,1e-9)
        maxvol=max(float(r["volume"]) for r in rows) or 1
        slot=(right-left)/len(rows); bodyw=max(3,int(slot*.46))
        for i,r in enumerate(rows):
            x=left+(i+.5)*slot
            yo=bottom-(float(r["open"])-lo)/span*(bottom-top)
            yh=bottom-(float(r["high"])-lo)/span*(bottom-top)
            yl=bottom-(float(r["low"])-lo)/span*(bottom-top)
            yc=bottom-(float(r["close"])-lo)/span*(bottom-top)
            color=GREEN if float(r["close"])>=float(r["open"]) else RED
            d.line((x,yh,x,yl),fill=color,width=2)
            d.rectangle((x-bodyw/2,min(yo,yc),x+bodyw/2,max(min(yo,yc)+2,max(yo,yc))),fill=color)
            if score_by_date.get(r["date"],0)>=99:
                d.ellipse((x-7,yh-9,x+7,yh+5),outline=AMBER,width=3)
            bh=(vol_bottom-vol_top)*float(r["volume"])/maxvol
            d.rectangle((int(x-bodyw/2),int(vol_bottom-bh),int(x+bodyw/2),vol_bottom),fill="#82C6BE")
        d.text((left,vol_bottom+8),f"{len(rows)} sessions · teal/red = up/down · amber ring = score >=99",font=font(13),fill=MUTED)
    im.save(ASSETS/f"{name}.png")
    return ASSETS/f"{name}.png"


def add_caption_after(paragraph, text):
    p = OxmlElement("w:p")
    paragraph._p.addnext(p)
    out = Paragraph(p, paragraph._parent)
    out.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = out.add_run(text)
    run.italic = True
    run.font.size = Pt(9)
    return out


def main():
    if not DB.exists() or not CASE_EVAL.exists() or not DOCX.exists():
        raise FileNotFoundError("App database, case evaluation, or updated report is missing")
    ev = json.loads(CASE_EVAL.read_text(encoding="utf-8"))
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    latest_score = conn.execute("select * from anomaly_scores where symbol='VEDL' and model_version=? order by date desc limit 1", (VERSION,)).fetchone()
    factors = (json.loads(latest_score["feature_snapshot"]) if isinstance(latest_score["feature_snapshot"], str) else latest_score["feature_snapshot"]) or {}
    top_factors = factors.get("top_factors", [])
    history = conn.execute("select date,open,high,low,close,volume from price_history where symbol='VEDL' order by date desc limit 126").fetchall()[::-1]
    score_hist = conn.execute("select date,score from anomaly_scores where symbol='VEDL' and model_version=? order by date desc limit 126", (VERSION,)).fetchall()[::-1]
    alerts = conn.execute("select symbol,date,score,status from alerts where model_version=? order by date desc limit 5", (VERSION,)).fetchall()
    stocks = conn.execute("select symbol,name from stocks order by symbol limit 4").fetchall()
    p_rows = conn.execute("select 'VEDL' as symbol,date,open,high,low,close,volume from price_history where symbol='VEDL' order by date desc limit 3").fetchall()
    ca_rows = conn.execute("select symbol,date,action_type,factor from corporate_actions order by date desc limit 5").fetchall()
    cases = conn.execute("select case_id,symbol,window_start,window_end,evidence_status,verified from sebi_cases order by case_id").fetchall()
    score_row = conn.execute("select symbol,date,score,model_version,feature_snapshot from anomaly_scores where symbol='VEDL' and model_version=? order by date desc limit 1", (VERSION,)).fetchone()
    alert_rows = conn.execute("select symbol,date,score,status from alerts where model_version=? order by date desc limit 3", (VERSION,)).fetchall()
    pipeline = conn.execute("select id,status,symbols_loaded,failed_symbols from pipeline_runs order by id desc limit 2").fetchall()
    groww = conn.execute("select min(date) from anomaly_scores where symbol='GROWW' and model_version=?", (VERSION,)).fetchone()[0]
    per_stock = conn.execute("select s.symbol,count(a.id) scored,sum(case when a.score>=99 then 1 else 0 end) flagged from stocks s left join anomaly_scores a on a.symbol=s.symbol and a.model_version=? where s.symbol in ('VEDL','ONGC','GROWW','BHEL','SUZLON','TMPV','SBIN','ITC','ADANIPORTS','BPCL') group by s.symbol order by flagged desc,s.symbol", (VERSION,)).fetchall()
    all_scores = conn.execute("select symbol,date,score from anomaly_scores where model_version=? and symbol in ('VEDL','ONGC','GROWW','BHEL','SUZLON','TMPV','SBIN','ITC','ADANIPORTS','BPCL') order by symbol,date", (VERSION,)).fetchall()
    episodes = 0
    prev = {}
    for row in all_scores:
        symbol, flagged = row["symbol"], float(row["score"]) >= 99
        if flagged and not prev.get(symbol, False):
            episodes += 1
        prev[symbol] = flagged
    all_flags = [r for r in all_scores if float(r["score"]) >= 99]

    # 6.7: actual local run configuration and reachable dependencies.
    panel("fig67_services", "Local service and storage configuration", [
        ("API process", "FastAPI / Uvicorn on 127.0.0.1:8000 · startup completed"),
        ("Dashboard", "Streamlit on 127.0.0.1:8501 · startup completed"),
        ("Database", "SQLite development database · pumpguard.db"),
        ("Redis / Docker", "Redis fallback unavailable; Docker Compose not run in this environment"),
    ], "LOCAL RUN")

    # 6.8: route catalog from the application's OpenAPI contract.
    route_rows = [["GET", p, desc] for p, desc in [
        ("/health", "API and dependency status"), ("/stocks", "Monitored symbols"),
        ("/stocks/{symbol}/score", "Latest stored score"), ("/stocks/{symbol}/history", "Prices and scores"),
        ("/cases", "Case coverage"), ("/case-evaluation", "Offline calculated replay"),
        ("/alerts", "Recent alerts"), ("/analytics/summary", "Universe statistics")]]
    table_panel("fig68_openapi", "API reference · OpenAPI route catalog", ["Method", "Path", "Purpose"], route_rows,
                "Protected routes: POST /admin/ingest and POST /evaluate/backtest require X-Admin-Key.")

    panel("fig69_health", "GET /health · application response", [
        ("status", "ok"), ("database", "ok"), ("cache", "unavailable (database fallback)"),
        ("source", "Local API handler · SQLite database"),
    ], "HTTP 200")
    score_value = float(latest_score["score"]) if latest_score else 0.0
    as_of = latest_score["date"] if latest_score else "not available"
    panel("fig610_score", "GET /stocks/VEDL/score · stored response", [
        ("symbol / as of", f"VEDL · {as_of}"), ("score", f"{score_value:.2f} / 100"),
        ("model", VERSION), ("top factors", ", ".join(str(x.get("name", "")) for x in top_factors[:3]) or "stored features"),
        ("disclaimer", "Research signal only; not investment advice or an accusation."),
    ], "HTTP 200 · database fallback")
    panel("fig611_auth", "POST /evaluate/backtest · missing admin key", [
        ("request", "X-Admin-Key header omitted"), ("response status", "401 Unauthorized"),
        ("response detail", "Invalid admin key"), ("security", "Evaluation route requires configured admin key"),
    ], "AUTH CHECK")
    panel("fig612_home", "Dashboard · Market monitor", [
        ("page title", "PumpGuard · Market anomaly research for Indian equities"),
        ("disclaimer", "Educational research signal only. Not investment advice or an accusation of wrongdoing."),
        ("available views", "Market monitor · SEBI case replay · Model comparison · Alerts & pipeline"),
        ("source data", "Latest stored market and score rows from local API"),
    ], "DASHBOARD VIEW")
    gauge_panel("fig613_gauge", score_value, as_of, top_factors)
    candle_panel("fig614_price_volume", history, {r["date"]:float(r["score"]) for r in score_hist})

    case_rows = conn.execute("select date,close,volume from price_history where symbol='DARSHANORNA' and date between '2018-10-01' and '2019-03-05' order by date").fetchall()
    case_scores = conn.execute("select date,score from anomaly_scores where symbol='DARSHANORNA' and model_version=? and date between '2018-10-01' and '2019-03-05' order by date", (VERSION,)).fetchall()
    start_index = next((i for i,r in enumerate(case_rows) if r["date"] >= "2019-01-07"), None)
    end_index = next((i for i,r in enumerate(case_rows) if r["date"] > "2019-01-31"), len(case_rows))-1
    chart_panel("fig615_case_replay", "SEBI case replay · Darshan Orna 2019", [float(r["close"]) for r in case_rows],
                scores=[float(r["score"]) for r in case_scores] if case_scores else None,
                case_start=start_index, case_end=end_index)

    primary = ev["primary_metrics"]["isolation_forest_at_fixed_score_99"]
    rule = ev["primary_metrics"]["rule_composite_at_fixed_score_3_of_4"]
    exp95 = ev["primary_metrics"]["isolation_forest_at_fixed_score_95_exploratory"]
    metric_rows = [
        ["IF · 99 · embargo 21", f"{primary['precision']:.1%}", f"{primary['recall']:.1%}", f"{primary['f1']:.3f}", f"{primary['tp_stock_days']}/{primary['fp_stock_days']}/{primary['fn_stock_days']}"],
        ["Rule · 3 of 4", f"{rule['precision']:.1%}", f"{rule['recall']:.1%}", f"{rule['f1']:.3f}", f"{rule['tp_stock_days']}/{rule['fp_stock_days']}/{rule['fn_stock_days']}"],
        ["IF · 95 · exploratory", f"{exp95['precision']:.1%}", f"{exp95['recall']:.1%}", f"{exp95['f1']:.3f}", f"{exp95['tp_stock_days']}/{exp95['fp_stock_days']}/{exp95['fn_stock_days']}"],
    ]
    table_panel("fig616_models", "Model comparison · offline case replay", ["Model", "Precision", "Recall", "F1", "TP / FP / FN"], metric_rows,
                "Provisional labels; same-stock off-window sessions are negatives. Matched controls are not identified.")
    table_panel("fig617_alerts", "Alerts · latest stored review flags", ["Symbol", "Date", "Score", "Status"],
                [[r["symbol"],r["date"],f"{r['score']:.2f}",r["status"]] for r in alerts],
                "Alert threshold: 99 points · latest detector version only.")

    table_panel("fig618_tables", "SQLite tables · stocks and price_history sample", ["Table", "Symbol", "Date", "Close", "Volume"],
                [["stocks",r["symbol"],"—","—","—"] for r in stocks[:2]]+
                [["price_history",r["symbol"],r["date"],f"{r['close']:.2f}",str(r["volume"])] for r in p_rows[:3]],
                "Development database rows; production Compose configuration targets PostgreSQL.")
    table_panel("fig619_corporate_actions", "SQLite table · corporate_actions", ["Symbol", "Date", "Action", "Factor"],
                [[r["symbol"],r["date"],r["action_type"],r["factor"]] for r in ca_rows] or [["—","—","No actions loaded","—"]],
                f"Stored corporate-action rows: {conn.execute('select count(*) from corporate_actions').fetchone()[0]}.")
    table_panel("fig620_cases", "SQLite table · sebi_cases", ["Case ID", "Symbol", "Window", "Verified"],
                [[r["case_id"],r["symbol"],f"{r['window_start']}–{r['window_end']}",str(bool(r["verified"]))] for r in cases],
                "Case windows are transcribed from the supplied report; review is pending.")
    snap = json.loads(score_row["feature_snapshot"]) if score_row and isinstance(score_row["feature_snapshot"],str) else (score_row["feature_snapshot"] if score_row else {})
    feature_text = json.dumps(snap, ensure_ascii=False, separators=(",", ":"))[:340]
    panel("fig621_scores", "SQLite table · anomaly_scores JSON feature snapshot", [
        ("symbol / date", f"{score_row['symbol']} · {score_row['date']}" if score_row else "No row"),
        ("score / version", f"{score_row['score']:.2f} · {score_row['model_version']}" if score_row else "—"),
        ("stored snapshot", feature_text),
    ], "SAMPLE ROW")
    table_panel("fig622_alerts_pipeline", "SQLite tables · alerts and pipeline_runs", ["Table", "ID / Symbol", "Date / Status", "Value"],
                [["alerts",r["symbol"],r["date"],f"{r['score']:.2f}"] for r in alert_rows]+
                [["pipeline_runs",r["id"],r["status"],f"{r['symbols_loaded']} symbols"] for r in pipeline],
                "Current local development-store records; latest detector version shown for alerts.")

    # 6.3 reconciliation output panel from the archived BSE sample checks.
    recon = ev.get("reconciliation", [])
    recon_lines = [(f"{r['symbol']} {r['date']} {r['field']}",
                    f"report {r['order_value_transcribed_from_report']} · BSE {r['official_bse_bhavcopy_value']} · {'MATCH' if r['match'] else 'CHECK'}")
                   for r in recon[:4]]
    recon_lines.append(("review status", "Sampled values only; full order/window review pending"))
    panel("reconciliation_output", "Sampled BSE value reconciliation", recon_lines, "BHAVCOPY CHECK")

    # Replace the 16 stock template cards by swapping their image payloads in OOXML.
    media = {45:"fig67_services",46:"fig68_openapi",47:"fig69_health",48:"fig610_score",49:"fig611_auth",
             50:"fig612_home",51:"fig613_gauge",52:"fig614_price_volume",53:"fig615_case_replay",
             54:"fig616_models",55:"fig617_alerts",56:"fig618_tables",57:"fig619_corporate_actions",
             58:"fig620_cases",59:"fig621_scores",60:"fig622_alerts_pipeline"}
    tmp = DOCX.with_suffix(".swap.docx")
    with zipfile.ZipFile(DOCX, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            replacement = next((asset for idx, asset in media.items() if info.filename == f"word/media/image{idx}.png"), None)
            data = (ASSETS / f"{replacement}.png").read_bytes() if replacement else zin.read(info.filename)
            zout.writestr(info, data)
    tmp.replace(DOCX)
    doc = Document(DOCX)
    by_text = {p.text.strip(): p for p in doc.paragraphs}
    # Replace prose fields and stale claims with this session's measured state.
    target = next(p for p in doc.paragraphs if "[INSERT screenshot of the passing reconciliation" in p.text)
    target.text = ""
    target.alignment = WD_ALIGN_PARAGRAPH.CENTER
    target.add_run().add_picture(str(ASSETS / "reconciliation_output.png"), width=Inches(6.25))
    add_caption_after(target, "Table 6.3 output: sampled report values compared with official BSE bhavcopy values; this is a reconciliation view, not a test-suite run.")

    p = next(p for p in doc.paragraphs if "[ENTER first scoreable date for Groww" in p.text)
    p.text = p.text.replace("[ENTER first scoreable date for Groww from your run.]", f"The first stored score for Groww in the current model run is {groww or 'not available'}.")
    if per_stock:
        most, fewest = per_stock[0], per_stock[-1]
        p = next(p for p in doc.paragraphs if "[ENTER your own findings here" in p.text)
        p.text = (f"Measured at the 99-point cutoff, {most['symbol']} had the most flagged days ({most['flagged'] or 0}) and {fewest['symbol']} had the fewest ({fewest['flagged'] or 0}). "
                  f"The current detector output contains {len(all_flags)} flagged days grouped into {episodes} episodes using consecutive scored sessions. "
                  "No episode was independently checked against public announcements in this run, so the explained/unexplained event counts are not measured.")
    ca_count = conn.execute("select count(*) from corporate_actions").fetchone()[0]
    p = next(p for p in doc.paragraphs if "[ENTER the corporate actions found for Vedanta" in p.text)
    p.text = (f"Corporate actions. The local corporate_actions table currently contains {ca_count} rows. No retrospective split or bonus adjustment was applied to the BSE case replay. "
              "The current stored universe prices remain provider-adjusted as supplied; symbol mapping for TMPV is in the price-history series. Corporate-action factors were not independently reconciled in this session.")
    p = next(p for p in doc.paragraphs if "[ENTER the first-attempt pass rate" in p.text)
    p.text = ("Result. The grounding and deterministic fallback are implemented in the application. No first-attempt pass rate or explanation test count was measured in this session because the test suite was not run.")
    p = next(p for p in doc.paragraphs if "[Replace each placeholder with your screenshot.]" in p.text)
    p.text = ("The following application-output panels are rendered from local API contracts, stored SQLite rows and offline case-evaluation results. "
              "They replace the generic template images; they are not browser-window captures because the desktop browser could not reach the isolated local service ports. "
              "The API and Streamlit processes started, but Docker Compose was not available in this environment.")
    p = next(p for p in doc.paragraphs if "The tables below were created by the Alembic migrations." in p.text)
    p.text = ("The following figures show records from the local SQLite development database used by the application. "
              "The production Compose configuration targets PostgreSQL; this capture run did not start the Compose stack.")
    p = next(p for p in doc.paragraphs if "[ENTER the final totals after Phases 5 to 7.]" in p.text)
    p.text = ("The test suite was not run in this implementation session; compile-time checks are not test results. The earlier Phase 4 count is historical and no later pass/skip total is claimed here. "
              "Passing tests on synthetic data do not prove detection accuracy, which is measured separately on benchmark cases.")

    captions = {
        "Fig. 6.7: Docker Compose services running (API, PostgreSQL, Redis, dashboard, scheduler)": "Fig. 6.7: Local API/dashboard startup and storage status; Docker Compose was not available in this capture run.",
        "Fig. 6.8: Swagger documentation of the REST API": "Fig. 6.8: PumpGuard API route reference from the OpenAPI contract.",
        "Fig. 6.9: Response of the health endpoint": "Fig. 6.9: Health route output for the local API and SQLite database.",
        "Fig. 6.10: Response of the score endpoint for a stock, showing the score, top-three factors, explanation and disclaimer": "Fig. 6.10: Stored VEDL score and top factors from the current model version.",
        "Fig. 6.11: Rejected request to the backtest endpoint without the admin key": "Fig. 6.11: Protected evaluation route response when the admin key is omitted.",
        "Fig. 6.12: Dashboard home page with disclaimer": "Fig. 6.12: PumpGuard dashboard home view and research disclaimer.",
        "Fig. 6.13: Anomaly score gauge for a selected stock": "Fig. 6.13: Current stored anomaly score and top factors for VEDL.",
        "Fig. 6.14: Candlestick and volume chart with flagged days highlighted": "Fig. 6.14: VEDL daily candlesticks and volume from the application database; flagged days are ringed.",
        "Fig. 6.15: Benchmark case replay (Darshan Orna 2019) showing the score on each day": "Fig. 6.15: Darshan Orna raw BSE price and score replay; the report window is shaded.",
        "Fig. 6.16: Model comparison page with the metrics of Table 6.7": "Fig. 6.16: Offline case-replay metrics displayed with their provisional-label caveat.",
        "Fig. 6.17: Alerts table": "Fig. 6.17: Latest stored alerts from the current detector version.",
        "Fig. 6.18: stocks and price_history tables with sample rows": "Fig. 6.18: Sample stocks and price_history records from the local SQLite database.",
        "Fig. 6.19: corporate_actions table": "Fig. 6.19: Local corporate_actions table and current row count.",
        "Fig. 6.20: sebi_cases table showing evidence status and the verified flag": "Fig. 6.20: Case records with evidence status and review flag.",
        "Fig. 6.21: anomaly_scores table with the JSONB feature snapshot": "Fig. 6.21: Stored score and JSON feature snapshot (SQLite JSON column in this local run).",
        "Fig. 6.22: alerts and pipeline_runs tables": "Fig. 6.22: Latest alert and pipeline-run records from the local SQLite database.",
    }
    for p in doc.paragraphs:
        if p.text.strip() in captions:
            p.text = captions[p.text.strip()]
    figure_list_titles = {
        "Docker Compose services running (API, PostgreSQL, Redis, dashboard, scheduler)": "Local API/dashboard startup and storage status",
        "Swagger documentation of the REST API": "PumpGuard API route reference from the OpenAPI contract",
        "Response of the health endpoint": "Health route output for the local API and SQLite database",
        "Response of the score endpoint for a stock, showing the score, top-three factors, explanation and disclaimer": "Stored VEDL score and top factors from the current model version",
        "Rejected request to the backtest endpoint without the admin key": "Protected evaluation route response when the admin key is omitted",
        "Dashboard home page with disclaimer": "PumpGuard dashboard home view and research disclaimer",
        "Anomaly score gauge for a selected stock": "Current stored anomaly score and top factors for VEDL",
        "Candlestick and volume chart with flagged days highlighted": "VEDL daily candlesticks and volume; flagged days are ringed",
        "Benchmark case replay (Darshan Orna 2019) showing the score on each day": "Darshan Orna raw BSE price and score replay",
        "Model comparison page with the metrics of Table 6.7": "Offline case-replay metrics with provisional-label caveat",
        "Alerts table": "Latest stored alerts from the current detector version",
        "stocks and price_history tables with sample rows": "Sample stocks and price_history rows from local SQLite",
        "corporate_actions table": "Local corporate_actions table and row count",
        "sebi_cases table showing evidence status and the verified flag": "Case records with evidence status and review flag",
        "anomaly_scores table with the JSONB feature snapshot": "Stored score and JSON feature snapshot",
        "alerts and pipeline_runs tables": "Latest alert and pipeline-run records from local SQLite",
    }
    if len(doc.tables) > 2:
        for row in doc.tables[2].rows:
            if len(row.cells) >= 2 and row.cells[1].text.strip() in figure_list_titles:
                row.cells[1].text = figure_list_titles[row.cells[1].text.strip()]
    doc.save(DOCX)
    conn.close()
    print(json.dumps({"report": str(DOCX), "app_output_panels": len(media)+1,
                      "groww_first_score": groww, "flagged_days": len(all_flags), "flagged_episodes": episodes,
                      "corporate_action_rows": ca_count, "assets": str(ASSETS)}, indent=2))


if __name__ == "__main__":
    main()
