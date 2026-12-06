# PumpGuard

PumpGuard is a research and educational application for exploring unusual daily price and volume behaviour in Indian equities. It is based on the supplied major-project report: an idempotent market-data pipeline, trailing-only features, walk-forward Isolation Forest scoring, transparent baselines and evaluation helpers, grounded explanations, a FastAPI service, PostgreSQL, Redis, a Streamlit/Plotly dashboard, and scheduled refreshes.

**Every score is a statistical anomaly signal. It is not investment advice and does not establish manipulation or wrongdoing.** The supplied report's case windows have been replayed offline against official BSE daily bhavcopy rows. The benchmark remains provisional: complete order/window adjudication and the matched-control identities and dates were not supplied.

## Run the stack

1. Install Docker Desktop with Compose.
2. Copy `.env.example` to `.env` and set a private `ADMIN_API_KEY` and database password.
3. Run `docker compose up --build`.
4. Open the dashboard at <http://localhost:8501> and the API docs at <http://localhost:8000/docs>.
5. Start the first refresh using `POST /admin/ingest` with `X-Admin-Key`. The scheduler repeats it on weekdays after market close (18:30 IST).

The first market-data refresh requires internet access. The application continues to serve previously stored prices if a later source request fails. Source coverage can vary by ticker, especially for old BSE SME cases; failed symbols are reported in `pipeline_runs` and must be reconciled before evaluation.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Database and cache health |
| GET | `/stocks` | Monitored universe and benchmark symbols |
| GET | `/stocks/{symbol}/history` | Price, volume, and stored-score history |
| GET | `/stocks/{symbol}/score` | Latest score, top factors, grounded explanation, disclaimer |
| GET | `/cases` | Case coverage and replay metadata |
| GET | `/case-evaluation` | Offline case metrics with label/data caveats |
| GET | `/alerts` | Recent stored alerts |
| POST | `/admin/ingest` | Protected data refresh and scoring run |
| POST | `/evaluate/backtest` | Protected benchmark availability report |
| GET | `/admin/pipeline-runs` | Protected ingestion run log |

## Research safeguards and current scope

- Feature reference windows are shifted to exclude the scored day; current-day values are only used as end-of-session observations. A live signal is therefore available after the daily bar closes.
- The detector fits on earlier observations only. Its displayed percentile is calibrated only against earlier detector outputs for that stock.
- Eleven feature inputs cover volume surprise, 5/20/60-session returns, volume-price divergence, range expansion, turnover, acceleration, a close-in-range proxy, consecutive up days, and short-window volume surprise.
- PostgreSQL stores OHLCV prices, case references, feature snapshots, scores, and pipeline runs. Redis caches latest score responses with a short TTL and degrades gracefully when unavailable.
- The LangGraph explanation graph uses an optional OpenAI-compatible model when `OPENAI_API_KEY` is set; otherwise it uses a deterministic template. Every draft passes a number and accusation-word check, with a safe template fallback. The scheduled pipeline uses the template to avoid per-alert model calls.
- Wilson intervals and precision/recall/F1/false-alarm calculations are available in `pumpguard.evaluation`. `scripts/evaluate_bse_cases.py` reproduces a provisional offline replay from official BSE rows (download with `scripts/fetch_bse_case_history.py`). Its day-level negatives are off-window sessions from the same case stocks because matched controls are unspecified; do not interpret this as matched-control precision. See `docs/CASE_PROVENANCE.md` and `docs/case_evaluation.json` for coverage, imputations, exclusions, and metrics.
- `scripts/update_project_report.py` refreshes the report tables. Run `scripts/create_report_app_outputs.py` afterwards to replace all report screenshot template boxes with output panels generated from the local database and case-evaluation file.
- The report lists logistic regression as a weak supervised comparator. It is exposed as an explicit availability check and will not fit on an inadequate number of verified cases.
- The scheduled worker ingests the ten-stock report universe and three referenced BSE cases. The offline case evaluator uses raw BSE OHLCV and fills absent sessions with carried-forward close and zero volume on the liquid-universe session calendar. Its results are provisional pending full corporate-action and case-label review.

## Repository layout

```text
src/pumpguard/  configuration, database, pipeline, features, detector, evaluation, API
dashboard/      Streamlit and Plotly interface
docs/           architecture notes, benchmark provenance, experiment register
tests/          deterministic unit and integration checks
```

## Development

Install the project with `pip install -e ".[dev]"`. Run `alembic upgrade head` to apply the database schema. Run `pytest`, `ruff check .`, and `mypy src` during development. The supplied report calls for PostgreSQL and Redis in integration/CI runs; CI starts PostgreSQL, and Docker Compose starts both services locally.

## Data and licensing note

Daily universe prices are requested from Yahoo Finance (`yfinance`) for convenience; this is a research feed, not an exchange-certified record. `scripts/fetch_bse_case_history.py` retrieves the archived BSE daily cash bhavcopy for the three case scrips. Raw downloads are locally stored under `data/` and ignored by Git; sampled values have been reconciled against figures transcribed in the report, while complete order review and corporate-action adjustment remain open. Review market-data terms before public deployment.
