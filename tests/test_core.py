import numpy as np
import pandas as pd

from pumpguard.evaluation import binary_metrics, wilson_interval
from pumpguard.explanation import explain
from pumpguard.features import FEATURE_COLUMNS, build_features


def prices(n=180):
    rng = np.random.default_rng(7)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, n)))
    return pd.DataFrame({"date": pd.date_range("2024-01-01", periods=n), "open": close * .999,
                         "high": close * 1.01, "low": close * .99, "close": close,
                         "volume": rng.integers(1000, 5000, n)})


def test_feature_values_before_future_mutation_are_unchanged():
    frame = prices()
    before = build_features(frame)
    changed = frame.copy()
    changed.loc[130:, ["open", "high", "low", "close", "volume"]] *= 4
    after = build_features(changed)
    cols = FEATURE_COLUMNS
    pd.testing.assert_frame_equal(before.loc[:129, cols], after.loc[:129, cols])


def test_feature_warmup_and_shape():
    result = build_features(prices())
    assert len(FEATURE_COLUMNS) == 11
    assert result.loc[:59, "return_60"].isna().all()


def test_wilson_interval_and_metrics():
    lo, hi = wilson_interval(0, 2)
    assert lo == 0 and 0.65 < hi < 0.66
    result = binary_metrics(1, 2, 1, 1000)
    assert result["precision"] == 1 / 3
    assert result["recall"] == 0.5
    assert result["f1"] == 0.4
    assert result["false_alarms_per_1000_stock_days"] == 2


def test_explanation_has_grounding_and_disclaimer():
    result = explain("VEDL", 42.25, [{"name": "volume_z20", "value": 3.1}])
    assert result["grounding_passed"]
    assert "42.25" in result["text"]
    assert "Not investment advice" in result["disclaimer"]
