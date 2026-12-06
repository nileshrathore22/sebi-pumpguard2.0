"""Walk-forward Isolation Forest and transparent alert baseline."""
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from pumpguard.features import FEATURE_COLUMNS

MODEL_VERSION = "iforest-walk-forward-v3-e21-calendar"


def score_walk_forward(features: pd.DataFrame, seed: int = 42, min_train: int = 60,
                       train_window: int = 504, calibration_window: int = 1000,
                       embargo: int = 21) -> pd.DataFrame:
    usable = features.dropna(subset=FEATURE_COLUMNS).reset_index(drop=True)
    rows = []
    raw_history: list[float] = []
    model = None
    fit_month = None
    for i, row in usable.iterrows():
        train_end = i - embargo
        if train_end < min_train:
            continue
        month = pd.Timestamp(row["date"]).strftime("%Y-%m")
        if month != fit_month:
            start = max(0, train_end - train_window)
            train = usable.loc[start:train_end - 1, FEATURE_COLUMNS]
            # One worker keeps repeated walk-forward refits quiet and reproducible
            # on systems with constrained or nonstandard parallel runtimes.
            model = IsolationForest(n_estimators=100, contamination="auto", random_state=seed, n_jobs=1)
            model.fit(train)
            fit_month = month
        assert model is not None
        raw = float(-model.score_samples(row[FEATURE_COLUMNS].to_frame().T)[0])
        prior = raw_history[-calibration_window:]
        score = float(100 * (sum(v <= raw for v in prior) / len(prior))) if prior else 0.0
        mean = train.mean()
        std = train.std(ddof=0).replace(0, np.nan)
        deviation = ((row[FEATURE_COLUMNS] - mean) / std).abs().replace([np.inf, -np.inf], np.nan).fillna(0)
        factors = deviation.sort_values(ascending=False).head(3)
        rows.append({"date": row["date"], "raw_score": raw, "score": round(score, 2),
                     "top_factors": [{"name": k, "value": round(float(row[k]), 4),
                                      "normalized_deviation": round(float(deviation[k]), 3)} for k in factors.index]})
        raw_history.append(raw)
    return pd.DataFrame(rows)


def rule_score(features: pd.DataFrame) -> pd.Series:
    """A small interpretable comparator; absolute cutoffs are fixed configuration, not labels."""
    return ((features["volume_z20"] >= 3).astype(int)
            + (features["return_5"] >= 0.15).astype(int)
            + (features["turnover_spike"] >= 3).astype(int)
            + (features["range_expansion"] >= 2).astype(int))


def logistic_baseline(features: pd.DataFrame, labels: pd.Series) -> dict:
    """Return explicit unavailability when the case count cannot support supervised fitting."""
    n_positive = int(labels.sum())
    if n_positive < 10 or labels.nunique() < 2:
        return {"available": False, "reason": "Too few verified positive cases for a defensible supervised estimate.", "positive_cases": n_positive}
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    model = make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", random_state=42))
    model.fit(features[FEATURE_COLUMNS].fillna(0), labels)
    return {"available": True, "model": model}
