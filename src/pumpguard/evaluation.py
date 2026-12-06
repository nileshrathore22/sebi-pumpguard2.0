from math import sqrt


def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if trials == 0:
        return (0.0, 1.0)
    if successes == 0:
        return (0.0, z * z / (trials + z * z))
    if successes == trials:
        return (trials / (trials + z * z), 1.0)
    p = successes / trials
    den = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / den
    half = z * sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / den
    return max(0.0, center - half), min(1.0, center + half)


def binary_metrics(tp: int, fp: int, fn: int, stock_days: int) -> dict:
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    p_ci = wilson_interval(tp, tp + fp)
    r_ci = wilson_interval(tp, tp + fn)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "precision_wilson_95": p_ci,
            "recall": recall, "recall_wilson_95": r_ci, "f1": f1,
            "false_alarms_per_1000_stock_days": fp * 1000 / stock_days if stock_days else None,
            "stock_days": stock_days}
