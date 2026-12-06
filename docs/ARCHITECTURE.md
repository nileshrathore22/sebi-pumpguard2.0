# Architecture and method notes

## Services

```mermaid
flowchart LR
  Y[Yahoo Finance daily feed] --> W[Scheduler / ingestion worker]
  W --> F[Trailing feature builder]
  F --> M[Walk-forward detector]
  M --> P[(PostgreSQL: prices, cases, scores, runs)]
  U[Streamlit + Plotly dashboard] --> A[FastAPI read API]
  A --> R[(Redis cache)]
  R --> P
  A --> E[Grounded explanation graph]
```

The dashboard reads precomputed rows. It never fits a detector. PostgreSQL and Redis are internal to the Compose network. The API and dashboard are the only host-published ports.

## Leakage policy

For a score dated *t*, rolling reference statistics are shifted by one row, so their windows end at *t−1*. Same-day close, high, low, volume, and return can contribute only after that day's bar is complete. Isolation Forest is fitted on feature rows preceding *t*. Percentile calibration uses prior raw scores only. Backtests must replay the same date order and must not refit on future data.

## Current benchmark policy

Three case references and order identifiers are seeded from the user's supplied report with `verified=false`. Reported performance is withheld pending (1) a primary-order review, (2) source-series reconciliation including splits/bonuses, and (3) a predeclared, matched control set. The text in the supplied report is provenance, not executable labels or validation evidence.

## Storage

The initial SQLAlchemy schema contains `stocks`, `price_history`, `sebi_cases`, `anomaly_scores`, and `pipeline_runs`. Daily prices are unique per symbol/date. Scores are unique per symbol/date/model version. Feature snapshots are JSON and retain the top three contributing feature values.
