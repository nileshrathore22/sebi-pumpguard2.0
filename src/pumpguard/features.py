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
    vol_scale20 = prior_vol_std.mask(prior_vol_std == 0, prior_vol_mean.abs().clip(lower=1))
    out["volume_z20"] = (volume - prior_vol_mean) / vol_scale20
    for w in FEATURE_WINDOWS:
        out[f"return_{w}"] = close / close.shift(w) - 1
    ret5_mean = out["return_5"].rolling(20, min_periods=10).mean()
    ret5_std = out["return_5"].rolling(20, min_periods=10).std(ddof=0)
    ret5_scale = ret5_std.mask(ret5_std == 0, 1.0)
    out["volume_price_divergence"] = out["volume_z20"] - ret5_mean / ret5_scale
    daily_range = x["high"] - x["low"]
    range_scale = prior_range.mask(prior_range == 0, 1.0)
    out["range_expansion"] = daily_range / range_scale
    turnover_scale = prior_turnover.mask(prior_turnover == 0, 1.0)
    out["turnover_spike"] = (close * volume) / turnover_scale
    out["price_acceleration"] = out["return_5"] - out["return_5"].shift(5)
    out["near_circuit_proxy"] = (close - x["low"]) / daily_range.replace(0, np.nan)
    out.loc[daily_range == 0, "near_circuit_proxy"] = 0.5
    up = (close > close.shift(1)).astype(int)
    groups = (up == 0).cumsum()
    out["consecutive_up_days"] = up.groupby(groups).cumsum().astype(float)
    prior_vol5_mean = volume.shift(1).rolling(5, min_periods=5).mean()
    prior_vol5_std = volume.shift(1).rolling(5, min_periods=5).std(ddof=0)
    vol_scale5 = prior_vol5_std.mask(prior_vol5_std == 0, prior_vol5_mean.abs().clip(lower=1))
    out["volume_z5"] = (volume - prior_vol5_mean) / vol_scale5
    out.insert(0, "date", pd.to_datetime(x["date"]).values)
    return out.replace([np.inf, -np.inf], np.nan)


FEATURE_COLUMNS = ["volume_z20", "return_5", "return_20", "return_60", "volume_price_divergence", "range_expansion", "turnover_spike", "price_acceleration", "near_circuit_proxy", "consecutive_up_days", "volume_z5"]
