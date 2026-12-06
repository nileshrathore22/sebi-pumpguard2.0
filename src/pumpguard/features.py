"""Trailing-window market features. Every rolling reference is shifted before scoring."""
import numpy as np
import pandas as pd

FEATURE_WINDOWS = (5, 20, 60)


def build_features(frame: pd.DataFrame, min_history: int = 60) -> pd.DataFrame:
    required = {"date", "open", "high", "low", "close", "volume"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing OHLCV columns: {', '.join(sorted(missing))}")
    x = frame.sort_values("date").drop_duplicates("date").copy().reset_index(drop=True)
    close = x["close"].astype(float).replace(0, np.nan)
    volume = x["volume"].astype(float)
    ret = close.pct_change()
    prior_vol_mean = volume.shift(1).rolling(20, min_periods=20).mean()
    prior_vol_std = volume.shift(1).rolling(20, min_periods=20).std(ddof=0)
    prior_turnover = (close * volume).shift(1).rolling(20, min_periods=20).mean()
    prior_range = (x["high"] - x["low"]).shift(1).rolling(20, min_periods=20).mean()
    out = pd.DataFrame(index=x.index)
    out["volume_z20"] = (volume - prior_vol_mean) / prior_vol_std.replace(0, np.nan)
    for w in FEATURE_WINDOWS:
        out[f"return_{w}"] = close / close.shift(w) - 1
    out["volume_price_divergence"] = out["volume_z20"] - out["return_5"].rolling(20, min_periods=10).mean() / out["return_5"].rolling(20, min_periods=10).std(ddof=0).replace(0, np.nan)
    out["range_expansion"] = (x["high"] - x["low"]) / prior_range.replace(0, np.nan)
    out["turnover_spike"] = (close * volume) / prior_turnover.replace(0, np.nan)
    out["price_acceleration"] = out["return_5"] - out["return_5"].shift(5)
    out["near_circuit_proxy"] = (close - x["low"]) / (x["high"] - x["low"]).replace(0, np.nan)
    up = (close > close.shift(1)).astype(int)
    groups = (up == 0).cumsum()
    out["consecutive_up_days"] = up.groupby(groups).cumsum().astype(float)
    out["volume_z5"] = (volume - volume.shift(1).rolling(5, min_periods=5).mean()) / volume.shift(1).rolling(5, min_periods=5).std(ddof=0).replace(0, np.nan)
    out.insert(0, "date", pd.to_datetime(x["date"]).values)
    return out.replace([np.inf, -np.inf], np.nan)


FEATURE_COLUMNS = ["volume_z20", "return_5", "return_20", "return_60", "volume_price_divergence", "range_expansion", "turnover_spike", "price_acceleration", "near_circuit_proxy", "consecutive_up_days", "volume_z5"]
