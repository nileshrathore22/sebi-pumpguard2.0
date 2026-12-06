"""Idempotent public-price ingestion, scoring, and benchmark evaluation."""
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import yfinance as yf
from sqlalchemy import select

from pumpguard.config import settings
from pumpguard.bhavcopy import load_local_bhavcopies
from pumpguard.db import SessionLocal
from pumpguard.detector import MODEL_VERSION, score_walk_forward
from pumpguard.features import build_features, FEATURE_COLUMNS
from pumpguard.explanation import explain
from pumpguard.models import Alert, AnomalyScore, CorporateAction, PipelineRun, PriceHistory, SebiCase, Stock
from pumpguard.universe import CASES, UNIVERSE

CASE_TICKERS = {"DARSHANORNA": "539884.BO", "UNISON": "538610.BO", "SHARPLINE": "543341.BO"}


def initialise_reference_data(session) -> None:
    for symbol, name, sector in UNIVERSE:
        stock = session.get(Stock, symbol)
        if stock is None:
            session.add(Stock(symbol=symbol, name=name, sector=sector))
    for case in CASES:
        if session.get(Stock, case["symbol"]) is None:
            session.add(Stock(symbol=case["symbol"], name=case["company"], exchange="BSE", sector="Benchmark case"))
        if session.get(SebiCase, case["case_id"]) is None:
            session.add(SebiCase(**{**case, "window_start": date.fromisoformat(case["window_start"]), "window_end": date.fromisoformat(case["window_end"])}))
    session.commit()


def fetch_history(symbol: str, period_start: str | None = None) -> pd.DataFrame:
    ticker = CASE_TICKERS.get(symbol, f"{symbol}.NS")
    local_bhavcopies = Path("data/bhavcopy/bse_case_history.csv")
    if symbol in CASE_TICKERS and local_bhavcopies.exists():
        return load_local_bhavcopies("data/bhavcopy", symbol)
    try:
        data = yf.Ticker(ticker).history(start=period_start or settings.data_start, auto_adjust=False, actions=True)
    except Exception:
        data = pd.DataFrame()
    if data.empty:
        try:
            return load_local_bhavcopies("data/bhavcopy", symbol)
        except Exception as exc:
            raise ValueError(f"No rows returned for {symbol} ({ticker}); local bhavcopy fallback failed: {exc}") from exc
    data = data.rename(columns={"Adj Close": "adjusted_close"}).reset_index()
    data.columns = [str(c).lower().replace(" ", "_") for c in data.columns]
    if "date" not in data and "datetime" in data:
        data = data.rename(columns={"datetime": "date"})
    if "adjusted_close" not in data:
        data["adjusted_close"] = data["close"]
    data = data.rename(columns={"dividends": "cash_dividends"})
    for column in ("stock_splits", "cash_dividends"):
        if column not in data:
            data[column] = 0.0
    data["date"] = pd.to_datetime(data["date"]).dt.date
    return data[["date", "open", "high", "low", "close", "adjusted_close", "volume", "stock_splits", "cash_dividends"]].dropna(subset=["close", "volume"])


def upsert_history(session, symbol: str, frame: pd.DataFrame) -> int:
    count = 0
    for row in frame.to_dict("records"):
        record = session.scalar(select(PriceHistory).where(PriceHistory.symbol == symbol, PriceHistory.date == row["date"]))
        values = {k: (int(row[k]) if k == "volume" else float(row[k]))
                  for k in ("open", "high", "low", "close", "adjusted_close", "volume")}
        if record is None:
            session.add(PriceHistory(symbol=symbol, date=row["date"], **values))
        else:
            for key, value in values.items():
                setattr(record, key, value)
        count += 1
    session.commit()
    return count


def upsert_corporate_actions(session, symbol: str, frame: pd.DataFrame) -> None:
    for row in frame.to_dict("records"):
        for action_type, column in (("split", "stock_splits"), ("dividend", "cash_dividends")):
            factor = float(row.get(column, 0) or 0)
            if factor <= 0:
                continue
            action = session.scalar(select(CorporateAction).where(CorporateAction.symbol == symbol,
                CorporateAction.date == row["date"], CorporateAction.action_type == action_type))
            if action is None:
                session.add(CorporateAction(symbol=symbol, date=row["date"], action_type=action_type,
                                            factor=factor, source_reference="Yahoo Finance daily history"))
            else:
                action.factor = factor
    session.commit()


def synchronize_alerts(session) -> None:
    cutoff = 100 * (1 - settings.alert_rate_budget)
    scores = session.scalars(select(AnomalyScore).where(AnomalyScore.score >= cutoff)).all()
    for score in scores:
        alert = session.scalar(select(Alert).where(Alert.symbol == score.symbol, Alert.date == score.date,
                                                   Alert.model_version == score.model_version))
        if alert is None:
            explanation = explain(score.symbol, score.score,
                                  score.feature_snapshot.get("top_factors", []), allow_llm=False)["text"]
            session.add(Alert(symbol=score.symbol, date=score.date, score=score.score,
                              model_version=score.model_version, explanation=explanation))
    session.commit()


def run_pipeline(symbols: list[str] | None = None) -> dict:
    with SessionLocal() as session:
        initialise_reference_data(session)
        run = PipelineRun(status="running")
        session.add(run)
        session.commit()
        failed = []
        succeeded = 0
        query = select(Stock).order_by(Stock.symbol)
        if symbols is not None:
            query = query.where(Stock.symbol.in_([s.upper() for s in symbols]))
        stocks = session.scalars(query).all()
        for stock in stocks:
            try:
                frame = fetch_history(stock.symbol)
                if stock.symbol in CASE_TICKERS and not frame.empty:
                    observed = set(frame["date"])
                    first, last = min(observed), max(observed)
                    market_dates = session.scalars(select(PriceHistory.date).where(
                        PriceHistory.symbol == "VEDL", PriceHistory.date >= first, PriceHistory.date <= last
                    )).all()
                    all_dates = sorted(observed.union(market_dates))
                    panel = frame.set_index("date").reindex(all_dates)
                    panel["close"] = panel["close"].ffill()
                    for column in ("open", "high", "low"):
                        panel[column] = panel[column].fillna(panel["close"])
                    panel["adjusted_close"] = panel["adjusted_close"].fillna(panel["close"])
                    panel["volume"] = panel["volume"].fillna(0)
                    frame = panel.reset_index(names="date")
                upsert_history(session, stock.symbol, frame)
                upsert_corporate_actions(session, stock.symbol, frame)
                price_rows = session.scalars(select(PriceHistory).where(PriceHistory.symbol == stock.symbol).order_by(PriceHistory.date)).all()
                market = pd.DataFrame([{"date": p.date, "open": p.open * p.adjusted_close / p.close,
                                        "high": p.high * p.adjusted_close / p.close,
                                        "low": p.low * p.adjusted_close / p.close,
                                        "close": p.adjusted_close, "volume": p.volume} for p in price_rows])
                if len(market) >= settings.min_history + 60:
                    features = build_features(market, settings.min_history)
                    scored = score_walk_forward(features, settings.model_seed, settings.min_history,
                                                embargo=settings.model_embargo)
                    for item in scored.to_dict("records"):
                        scored_date = pd.Timestamp(item["date"]).date()
                        obj = session.scalar(select(AnomalyScore).where(AnomalyScore.symbol == stock.symbol, AnomalyScore.date == scored_date, AnomalyScore.model_version == MODEL_VERSION))
                        payload = {"score": item["score"], "raw_score": item["raw_score"], "feature_snapshot": {"top_factors": item["top_factors"], "feature_names": FEATURE_COLUMNS}}
                        if obj is None:
                            session.add(AnomalyScore(symbol=stock.symbol, date=scored_date, model_version=MODEL_VERSION, **payload))
                        else:
                            for key, value in payload.items():
                                setattr(obj, key, value)
                        if item["score"] >= 100 * (1 - settings.alert_rate_budget):
                            alert = session.scalar(select(Alert).where(Alert.symbol == stock.symbol,
                                Alert.date == scored_date, Alert.model_version == MODEL_VERSION))
                            grounded = explain(stock.symbol, item["score"], item["top_factors"], allow_llm=False)
                            if alert is None:
                                session.add(Alert(symbol=stock.symbol, date=scored_date, score=item["score"],
                                    model_version=MODEL_VERSION, explanation=grounded["text"]))
                            else:
                                alert.score = item["score"]
                                alert.explanation = grounded["text"]
                    session.commit()
                succeeded += 1
            except Exception as exc:  # one provider failure must not stop other symbols
                session.rollback()
                failed.append({"symbol": stock.symbol, "error": str(exc)[:500]})
        synchronize_alerts(session)
        run.finished_at = datetime.utcnow()
        run.status = "partial" if failed and succeeded else "failed" if failed else "completed"
        run.symbols_loaded = succeeded
        run.failed_symbols = failed
        session.commit()
        return {"run_id": run.id, "status": run.status, "symbols_loaded": succeeded, "failed_symbols": failed}


def evaluate_cases(session) -> dict:
    cases = session.scalars(select(SebiCase)).all()
    results = []
    for case in cases:
        scores = session.scalars(select(AnomalyScore).where(AnomalyScore.symbol == case.symbol, AnomalyScore.date >= case.window_start, AnomalyScore.date <= case.window_end).order_by(AnomalyScore.date)).all()
        prices = session.scalar(select(PriceHistory).where(PriceHistory.symbol == case.symbol))
        results.append({"case_id": case.case_id, "company": case.company, "symbol": case.symbol,
                        "verified": case.verified, "evidence_status": case.evidence_status,
                        "window_start": case.window_start.isoformat(), "window_end": case.window_end.isoformat(),
                        "scored_days": len(scores), "peak_score": max((s.score for s in scores), default=None),
                        "first_scored_day": min((s.date for s in scores), default=None),
                        "data_available": prices is not None})
    # Counts are useful diagnostics, but no benchmark precision/recall is reported until cases
    # and matched controls have been reviewed and verified by a human.
    return {"cases": results, "metrics_available": False,
            "reason": "Benchmark labels and matched controls require manual order and data reconciliation before performance metrics are valid."}
