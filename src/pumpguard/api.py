from contextlib import asynccontextmanager
from datetime import date
import json
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from redis import Redis
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from pumpguard.config import settings
from pumpguard.db import Base, engine, get_db
from pumpguard.detector import MODEL_VERSION
from pumpguard.explanation import explain
from pumpguard.models import Alert, AnomalyScore, PipelineRun, PriceHistory, SebiCase, Stock
from pumpguard.pipeline import evaluate_cases, initialise_reference_data, run_pipeline, synchronize_alerts


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    from pumpguard.db import SessionLocal
    with SessionLocal() as session:
        initialise_reference_data(session)
        synchronize_alerts(session)
    yield


app = FastAPI(title="PumpGuard API", version="0.1.0", description="Auditable market anomaly research signals; not advice or accusations.", lifespan=lifespan)
CASE_EVALUATION_PATH = Path(__file__).resolve().parents[2] / "docs" / "case_evaluation.json"


def cache_client():
    try:
        client = Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=0.25)
        client.ping()
        return client
    except Exception:
        return None


@app.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    redis = cache_client()
    return {"status": "ok", "database": "ok", "cache": "ok" if redis else "unavailable (database fallback)"}


@app.get("/stocks")
def list_stocks(db: Session = Depends(get_db)):
    rows = db.scalars(select(Stock).order_by(Stock.symbol)).all()
    return [{"symbol": s.symbol, "name": s.name, "exchange": s.exchange, "sector": s.sector} for s in rows]


@app.get("/stocks/{symbol}/score")
def latest_score(symbol: str, db: Session = Depends(get_db)):
    key = f"pumpguard:score:{symbol.upper()}"
    cache = cache_client()
    if cache:
        try:
            value = cache.get(key)
            if value:
                import json
                return json.loads(value)
        except Exception:
            pass
    stock = db.get(Stock, symbol.upper())
    score = db.scalar(select(AnomalyScore).where(AnomalyScore.symbol == symbol.upper(),
        AnomalyScore.model_version == MODEL_VERSION).order_by(AnomalyScore.date.desc()).limit(1))
    if stock is None:
        raise HTTPException(404, "Unknown stock symbol")
    if score is None:
        raise HTTPException(404, "No score is available. Run the ingestion pipeline first.")
    factors = score.feature_snapshot.get("top_factors", [])
    explanation = explain(stock.symbol, score.score, factors)
    result = {"symbol": stock.symbol, "name": stock.name, "as_of_date": score.date.isoformat(), "score": score.score,
              "raw_score": score.raw_score, "model_version": score.model_version, "top_factors": factors,
              "alert_threshold": 100 * (1 - settings.alert_rate_budget),
              "alert": score.score >= 100 * (1 - settings.alert_rate_budget),
              "explanation": explanation["text"], "disclaimer": explanation["disclaimer"],
              "grounding_passed": explanation["grounding_passed"]}
    if cache:
        try:
            import json
            cache.setex(key, 900, json.dumps(result))
        except Exception:
            pass
    return result


@app.get("/stocks/{symbol}/history")
def history(symbol: str, start: date | None = None, end: date | None = None, db: Session = Depends(get_db)):
    query = select(PriceHistory).where(PriceHistory.symbol == symbol.upper())
    if start:
        query = query.where(PriceHistory.date >= start)
    if end:
        query = query.where(PriceHistory.date <= end)
    rows = db.scalars(query.order_by(PriceHistory.date)).all()
    score_rows = db.scalars(select(AnomalyScore).where(AnomalyScore.symbol == symbol.upper(),
        AnomalyScore.model_version == MODEL_VERSION).order_by(AnomalyScore.date)).all()
    scores = {r.date: r.score for r in score_rows}
    return [{"date": r.date.isoformat(), "open": r.open, "high": r.high, "low": r.low,
             "close": r.adjusted_close, "raw_close": r.close, "volume": r.volume,
             "score": scores.get(r.date)} for r in rows]


@app.get("/cases")
def cases(db: Session = Depends(get_db)):
    return evaluate_cases(db)


@app.get("/case-evaluation")
def case_evaluation():
    """Return the offline case replay with its provisional-label caveats."""
    if not CASE_EVALUATION_PATH.exists():
        raise HTTPException(404, "Offline case evaluation has not been generated")
    return json.loads(CASE_EVALUATION_PATH.read_text(encoding="utf-8"))


@app.get("/alerts")
def alerts(limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.scalars(select(Alert).where(Alert.model_version == MODEL_VERSION).order_by(Alert.date.desc()).limit(limit)).all()
    return [{"symbol": r.symbol, "date": r.date.isoformat(), "score": r.score,
             "model_version": r.model_version, "explanation": r.explanation,
             "status": r.status} for r in rows]


@app.get("/analytics/summary")
def analytics_summary(db: Session = Depends(get_db)):
    threshold = 100 * (1 - settings.alert_rate_budget)
    rows = db.execute(select(Stock.symbol, Stock.name, func.count(AnomalyScore.id),
        func.coalesce(func.sum(case((AnomalyScore.score >= threshold, 1), else_=0)), 0),
        func.max(AnomalyScore.score)).outerjoin(AnomalyScore, (Stock.symbol == AnomalyScore.symbol) &
        (AnomalyScore.model_version == MODEL_VERSION))
        .group_by(Stock.symbol, Stock.name).order_by(Stock.symbol)).all()
    result = []
    for symbol, name, scored, flagged, peak in rows:
        peak_date = db.scalar(select(AnomalyScore.date).where(AnomalyScore.symbol == symbol,
            AnomalyScore.model_version == MODEL_VERSION, AnomalyScore.score == peak).order_by(AnomalyScore.date).limit(1)) if peak is not None else None
        result.append({"symbol": symbol, "name": name, "scored_days": scored, "flagged_days": flagged,
            "flagged_days_per_1000": round(flagged * 1000 / scored, 2) if scored else None,
            "highest_score": peak, "highest_score_date": peak_date.isoformat() if peak_date else None})
    total_scored = sum(r["scored_days"] for r in result)
    total_flagged = sum(r["flagged_days"] for r in result)
    return {"threshold": threshold, "alert_rate_budget": settings.alert_rate_budget, "stocks": result,
            "scored_stock_days": total_scored, "flagged_days": total_flagged,
            "flagged_days_per_1000": round(total_flagged * 1000 / total_scored, 2) if total_scored else None}


@app.post("/admin/ingest")
def ingest(x_admin_key: str = Header(default="")):
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(401, "Invalid admin key")
    return run_pipeline()


@app.post("/evaluate/backtest")
def backtest(x_admin_key: str = Header(default=""), db: Session = Depends(get_db)):
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(401, "Invalid admin key")
    return evaluate_cases(db)


@app.get("/admin/pipeline-runs")
def pipeline_runs(limit: int = Query(20, ge=1, le=100), x_admin_key: str = Header(default=""), db: Session = Depends(get_db)):
    if x_admin_key != settings.admin_api_key:
        raise HTTPException(401, "Invalid admin key")
    rows = db.scalars(select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(limit)).all()
    return [{"id": r.id, "started_at": r.started_at.isoformat(), "finished_at": r.finished_at.isoformat() if r.finished_at else None,
             "status": r.status, "symbols_loaded": r.symbols_loaded, "failed_symbols": r.failed_symbols} for r in rows]
