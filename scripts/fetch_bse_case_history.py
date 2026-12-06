"""Fetch and filter primary BSE daily bhavcopies for the report's case scrips.

Downloads the official legacy BSE equity bhavcopy archive from 2018 through
2022, keeps only the three case scrips, and writes normalized daily CSVs under
data/bhavcopy (ignored by Git because raw market data is not redistributed).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from threading import local
from time import sleep
from zipfile import BadZipFile, ZipFile

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "bhavcopy"
DEST.mkdir(parents=True, exist_ok=True)
SCRIPS = {"539884": "DARSHANORNA", "538610": "UNISON", "543341": "SHARPLINE"}
THREAD = local()


def session() -> requests.Session:
    if not hasattr(THREAD, "session"):
        THREAD.session = requests.Session()
        THREAD.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Referer": "https://www.bseindia.com/",
        })
        THREAD.session.get("https://www.bseindia.com/", timeout=30)
        THREAD.last_request = 0.0
    return THREAD.session


def fetch_day(day: date) -> tuple[date, int, str | None]:
    output = DEST / f"BSE_EQ_{day:%Y%m%d}.csv"
    if output.exists():
        return day, 0, None
    s = session()
    # Keep each worker below two requests per second; four workers remain below
    # the exchange's documented public-site request cadence.
    elapsed = pd.Timestamp.now().timestamp() - THREAD.last_request
    if elapsed < 0.52:
        sleep(0.52 - elapsed)
    url = f"https://www.bseindia.com/download/Bhavcopy/Equity/EQ{day:%d%m%y}_CSV.ZIP"
    for attempt in range(4):
        try:
            response = s.get(url, timeout=30)
            THREAD.last_request = pd.Timestamp.now().timestamp()
            if response.status_code == 404:
                return day, 0, None
            if response.status_code in (403, 429, 500, 502, 503, 504):
                if attempt < 3:
                    sleep(2 ** (attempt + 1))
                    continue
                return day, 0, f"HTTP {response.status_code}"
            response.raise_for_status()
            with ZipFile(BytesIO(response.content)) as archive:
                raw = pd.read_csv(archive.open(archive.namelist()[0]), dtype={"SC_CODE": str})
            raw["SC_CODE"] = raw["SC_CODE"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
            raw = raw.loc[raw["SC_CODE"].isin(SCRIPS)]
            if raw.empty:
                return day, 0, None
            frame = pd.DataFrame({
                "date": day.isoformat(),
                "symbol": raw["SC_CODE"].map(SCRIPS),
                "sc_code": raw["SC_CODE"],
                "open": raw["OPEN"], "high": raw["HIGH"], "low": raw["LOW"],
                "close": raw["CLOSE"], "volume": raw["NO_OF_SHRS"],
            })
            frame.to_csv(output, index=False)
            return day, len(frame), None
        except (requests.RequestException, BadZipFile, KeyError, ValueError) as exc:
            if attempt == 3:
                return day, 0, str(exc)
            sleep(2 ** (attempt + 1))
    return day, 0, "unknown fetch error"


def main() -> None:
    start, end = date(2018, 1, 1), date(2022, 8, 19)
    days = []
    day = start
    while day <= end:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    total, errors = 0, []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(fetch_day, day) for day in days]
        for index, future in enumerate(as_completed(futures), 1):
            day, rows, error = future.result()
            total += rows
            if error:
                errors.append((day.isoformat(), error))
            if index % 100 == 0 or index == len(futures):
                print(f"Processed {index}/{len(futures)} weekdays; retained {total} case rows; errors={len(errors)}", flush=True)
    parts = [pd.read_csv(path, dtype={"sc_code": str}) for path in sorted(DEST.glob("BSE_EQ_*.csv"))]
    if parts:
        all_rows = pd.concat(parts, ignore_index=True).drop_duplicates(["symbol", "date"]).sort_values(["symbol", "date"])
        all_rows.to_csv(DEST / "bse_case_history.csv", index=False)
        print("Rows by symbol:")
        print(all_rows.groupby("symbol").agg(first_date=("date", "min"), last_date=("date", "max"), sessions=("date", "count")).to_string())
    print(f"Data directory: {DEST}")
    if errors:
        print("Errors:", errors[:20])


if __name__ == "__main__":
    main()
