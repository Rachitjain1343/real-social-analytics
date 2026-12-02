"""FORECAST: next week's active users and posts, with a scikit-learn linear regression.

The model is deliberately simple: a straight-line trend through the last WINDOW
complete weeks (x = week number, y = the weekly value). Real Social is young, so
a few weeks of history is all there is; a trend line is honest about that, and
the dashboard shows how it did against a naive "same as last week" guess.

  * Only complete weeks are used to fit (the current week is still filling up).
  * Two predictions per metric: this week (horizon 1) and next week (horizon 2).
  * An 80% prediction interval from the residual spread, widening with distance.
  * A walk-forward backtest: refit on the weeks before each of the last few
    weeks, predict it, and compare the error with the naive guess.
  * Predictions and bounds never go below zero.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

METRICS = ["active_users", "posts"]
WINDOW = 12          # complete weeks used to fit
MIN_WEEKS = 4        # fewer than this: no forecast (a line through 3 points is a guess)
BACKTEST_WEEKS = 4   # how many recent weeks the backtest scores
Z80 = 1.2816         # two-sided 80% normal quantile
MODEL = "Linear trend (scikit-learn LinearRegression)"

COLUMNS = ["metric", "target_week", "horizon", "predicted", "lower", "upper", "weeks_used",
           "slope", "mae", "naive_mae", "model"]


def _fit(y: np.ndarray) -> LinearRegression:
    x = np.arange(len(y)).reshape(-1, 1)
    return LinearRegression().fit(x, y)


def _interval(model: LinearRegression, y: np.ndarray, x_new: float) -> float:
    """Half-width of the 80% prediction interval at x_new (classic OLS formula)."""
    n = len(y)
    x = np.arange(n)
    resid = y - model.predict(x.reshape(-1, 1))
    s = np.sqrt((resid ** 2).sum() / (n - 2)) if n > 2 else 0.0
    sxx = ((x - x.mean()) ** 2).sum()
    return float(Z80 * s * np.sqrt(1 + 1 / n + (x_new - x.mean()) ** 2 / sxx))


def backtest(y: np.ndarray) -> tuple[float | None, float | None]:
    """Mean absolute error of one-week-ahead predictions over the last few weeks,
    for the model and for the naive "same as last week" guess."""
    errs, naive = [], []
    for k in range(max(MIN_WEEKS - 1, len(y) - BACKTEST_WEEKS), len(y)):
        train = y[max(0, k - WINDOW):k]
        if len(train) < MIN_WEEKS - 1:
            continue
        pred = max(0.0, float(_fit(train).predict([[len(train)]])[0]))
        errs.append(abs(pred - y[k]))
        naive.append(abs(y[k - 1] - y[k]))
    if not errs:
        return None, None
    return float(np.mean(errs)), float(np.mean(naive))


def forecast(weekly: pd.DataFrame, today: date) -> pd.DataFrame:
    """weekly: one row per week (Monday date) with METRICS and `complete`.
    Returns one row per (metric, target week), or no rows if history is too short."""
    done = weekly[weekly["complete"]].sort_values("week").tail(WINDOW)
    if len(done) < MIN_WEEKS:
        return pd.DataFrame(columns=COLUMNS)
    this_week = today - timedelta(days=today.weekday())
    last_done = done["week"].iloc[-1]
    rows = []
    for metric in METRICS:
        y = done[metric].to_numpy(dtype=float)
        model = _fit(y)
        mae, naive_mae = backtest(weekly[weekly["complete"]].sort_values("week")[metric].to_numpy(dtype=float))
        for horizon, target in ((1, this_week), (2, this_week + timedelta(days=7))):
            steps = (target - last_done).days // 7          # 1 if last week is complete
            x_new = len(y) - 1 + steps
            pred = float(model.predict([[x_new]])[0])
            half = _interval(model, y, x_new)
            rows.append({
                "metric": metric, "target_week": target, "horizon": horizon,
                "predicted": round(max(0.0, pred), 2),
                "lower": round(max(0.0, pred - half), 2), "upper": round(max(0.0, pred + half), 2),
                "weeks_used": len(y), "slope": round(float(model.coef_[0]), 3),
                "mae": None if mae is None else round(mae, 2),
                "naive_mae": None if naive_mae is None else round(naive_mae, 2),
                "model": MODEL,
            })
    return pd.DataFrame(rows, columns=COLUMNS)
