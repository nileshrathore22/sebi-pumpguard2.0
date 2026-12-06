# Benchmark case provenance

The case names, windows, order references, and scheme channels were transcribed from the supplied project report. They are loaded with `verified=false`; these records are metadata only until a reviewer obtains the full primary SEBI orders and reconciles the OHLCV series.

The BSE scrip identifiers are supported by primary BSE company filings:

- Darshan Orna Limited — BSE scrip code 539884 ([BSE filing](https://www.bseindia.com/xml-data/corpfiling/AttachHis/8ef020a0-936c-44b9-9c2c-ad63ce258399.pdf)).
- Unison Metals Limited — BSE scrip code 538610 ([BSE filing](https://www.bseindia.com/xml-data/corpfiling/AttachHis/10c9c234-8449-457f-b18a-0f625aba43f2.pdf)).
- Sharpline Broadcast Limited — BSE scrip code 543341 ([BSE filing](https://www.bseindia.com/xml-data/corpfiling/AttachHis/6aa618c4-2e79-49ee-9cf4-3288a803cd75.pdf)).

The initial fetch run did not retrieve usable BSE history for these symbols from Yahoo Finance. A local NSE/BSE bhavcopy CSV fallback exists in `pumpguard.bhavcopy`; it must be populated with legally usable files before case scores can be evaluated. No case metrics are reported until the case series, corporate actions, labels, and matched controls have all been reviewed.
