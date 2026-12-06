"""Re-score already stored OHLCV locally under the current detector version."""
from __future__ import annotations

import pandas as pd
from sqlalchemy import select

from pumpguard.config import settings
from pumpguard.db import SessionLocal
from pumpguard.detector import MODEL_VERSION, score_walk_forward
from pumpguard.explanation import explain
from pumpguard.features import FEATURE_COLUMNS, build_features
from pumpguard.models import Alert, AnomalyScore, PriceHistory, Stock


def main() -> None:
    counts = {}
    with SessionLocal() as session:
        symbols = session.scalars(select(Stock.symbol).order_by(Stock.symbol)).all()
        for symbol in symbols:
            prices = session.scalars(select(PriceHistory).where(PriceHistory.symbol == symbol)
                                     .order_by(PriceHistory.date)).all()
            if len(prices) < settings.min_history + 60:
                counts[symbol] = 0
                continue
            market = pd.DataFrame([{
                "date": row.date,
                "open": row.open * row.adjusted_close / row.close if row.close else row.open,
                "high": row.high * row.adjusted_close / row.close if row.close else row.high,
                "low": row.low * row.adjusted_close / row.close if row.close else row.low,
                "close": row.adjusted_close, "volume": row.volume,
            } for row in prices])
            features = build_features(market, settings.min_history)
            result = score_walk_forward(features, settings.model_seed, settings.min_history,
                                        embargo=settings.model_embargo)
            for item in result.to_dict("records"):
                scored_date = pd.Timestamp(item["date"]).date()
                score = session.scalar(select(AnomalyScore).where(
                    AnomalyScore.symbol == symbol, AnomalyScore.date == scored_date,
                    AnomalyScore.model_version == MODEL_VERSION))
                payload = {"score": item["score"], "raw_score": item["raw_score"],
                           "feature_snapshot": {"top_factors": item["top_factors"], "feature_names": FEATURE_COLUMNS}}
                if score is None:
                    session.add(AnomalyScore(symbol=symbol, date=scored_date, model_version=MODEL_VERSION, **payload))
                else:
                    for key, value in payload.items():
                        setattr(score, key, value)
                if item["score"] >= 100 * (1 - settings.alert_rate_budget):
                    alert = session.scalar(select(Alert).where(Alert.symbol == symbol, Alert.date == scored_date,
                                                               Alert.model_version == MODEL_VERSION))
                    explanation = explain(symbol, item["score"], item["top_factors"], allow_llm=False)["text"]
                    if alert is None:
                        session.add(Alert(symbol=symbol, date=scored_date, score=item["score"],
                                          model_version=MODEL_VERSION, explanation=explanation))
                    else:
                        alert.score, alert.explanation = item["score"], explanation
            session.commit()
            counts[symbol] = len(result)
            print(f"{symbol}: {len(result)} scored sessions", flush=True)
    print(f"Detector {MODEL_VERSION}; scored sessions: {counts}")


if __name__ == "__main__":
    main()
