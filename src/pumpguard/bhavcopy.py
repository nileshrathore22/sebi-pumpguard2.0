"""Readers for locally downloaded NSE/BSE end-of-day bhavcopy CSV files."""
from pathlib import Path

import pandas as pd

ALIASES = {
    "date": ("date", "trading_date", "trad_dt", "timestamp"),
    "symbol": ("symbol", "ticker", "tckrsymb", "sc_name", "security_name"),
    "code": ("sc_code", "scrip_code", "security_code"),
    "open": ("open", "open_price", "opnpric"),
    "high": ("high", "high_price", "hghpric"),
    "low": ("low", "low_price", "lwpric"),
    "close": ("close", "close_price", "clspric"),
    "volume": ("volume", "traded_volume", "ttltradgvol", "no_of_shrs", "tottrdqty"),
}
BSE_CODES = {"DARSHANORNA": "539884", "UNISON": "538610", "SHARPLINE": "543341"}


def parse_bhavcopy(path: str | Path, symbol: str) -> pd.DataFrame:
    raw = pd.read_csv(path)
    names = {str(c).strip().lower().replace(" ", "_"): c for c in raw.columns}
    selected = {}
    for target, candidates in ALIASES.items():
        match = next((names[c] for c in candidates if c in names), None)
        if match is None and target != "code":
            raise ValueError(f"Bhavcopy is missing a {target} column: {path}")
        if match is not None:
            selected[target] = match
    frame = raw.rename(columns={source: target for target, source in selected.items()})
    symbol_values = frame["symbol"].astype(str).str.strip().str.upper()
    aliases = {symbol.upper(), symbol.upper() + ".NS", symbol.upper() + ".BO"}
    mask = symbol_values.isin(aliases)
    if "code" in frame and symbol.upper() in BSE_CODES:
        code_values = frame["code"].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
        mask |= code_values.eq(BSE_CODES[symbol.upper()])
    frame = frame.loc[mask]
    if frame.empty:
        raise ValueError(f"No rows for {symbol} in bhavcopy {path}")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.date
    for column in ("open", "high", "low", "close", "volume"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["adjusted_close"] = frame["close"]
    return frame[["date", "open", "high", "low", "close", "adjusted_close", "volume"]].dropna()


def load_local_bhavcopies(directory: str | Path, symbol: str) -> pd.DataFrame:
    canonical = Path(directory) / "bse_case_history.csv"
    if canonical.exists():
        return parse_bhavcopy(canonical, symbol).drop_duplicates("date").sort_values("date")
    files = sorted(Path(directory).glob("*.csv"))
    frames = []
    for path in files:
        try:
            frames.append(parse_bhavcopy(path, symbol))
        except ValueError as exc:
            if "No rows for" not in str(exc):
                raise
    if not frames:
        raise FileNotFoundError(f"No usable local bhavcopy rows for {symbol} in {directory}")
    return pd.concat(frames, ignore_index=True).drop_duplicates("date").sort_values("date")
