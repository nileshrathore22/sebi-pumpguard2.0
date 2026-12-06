# Benchmark case provenance

The case names, event windows, scheme descriptions, and order references were transcribed from the supplied project report. Raw daily OHLCV was downloaded from the official BSE archived cash-market bhavcopy for the symbols below and saved locally in `data/bhavcopy/bse_case_history.csv` (ignored by Git).

| Company | BSE scrip code | Reconciled report values |
|---|---:|---|
| Darshan Orna Limited | 539884 | 3 sampled rows matched, including 2019-01-07 OHLCV and 2019-01-31 close |
| Unison Metals Limited | 538610 | 1 sampled row matched: 2021-12-31 close |
| Sharpline Broadcast Limited | 543341 | No benchmark score: fewer than 60 prior BSE sessions in the available series |

Primary BSE filings identify the scrip codes: [Darshan Orna](https://www.bseindia.com/xml-data/corpfiling/AttachHis/8ef020a0-936c-44b9-9c2c-ad63ce258399.pdf), [Unison Metals](https://www.bseindia.com/xml-data/corpfiling/AttachHis/10c9c234-8449-457f-b18a-0f625aba43f2.pdf), and [Sharpline Broadcast](https://www.bseindia.com/xml-data/corpfiling/AttachHis/6aa618c4-2e79-49ee-9cf4-3288a803cd75.pdf).

Case windows are not independently adjudicated against complete SEBI orders, and the report does not identify matched-control tickers or windows. Accordingly, the evaluation uses the two report windows with at least 60 prior market sessions as positive stock-days and same-stock off-window sessions as negative stock-days. Precision is conditional on this explicitly limited labeling rule; it is not matched-control precision or evidence of wrongdoing.

For sessions absent from a thinly traded scrip’s bhavcopy, the evaluator aligns the series to the stored liquid-universe session calendar, carries forward the last close into OHLC, and assigns zero volume. This allows the application’s causal features to be calculated on a continuous session panel. Imputed sessions are reported as zero-volume/missing and are not represented as exchange-observed trades. Darshan Orna had 22/60 observed rows in the 60 sessions before its 2019 window; Unison had 60/60. Both windows are eligible under the frozen 60-session minimum. Sharpline had only 7/19 observed rows before its window and is excluded from primary benchmark metrics.

The full per-row source, sampled reconciliation, coverage, exclusions, scores, confusion counts, confidence intervals, and figure are recorded in `docs/case_evaluation.json` and `docs/report-assets/bse_case_replay.png`. Raw downloaded market rows are intentionally not committed; rerun `scripts/fetch_bse_case_history.py` to retrieve them from the BSE archive.
