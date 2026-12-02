"""Tests for the weekly table and the linear-regression forecast (no database needed)."""
from datetime import date, timedelta

import pandas as pd
import pytest

from pipeline.checks import run_checks
from pipeline.forecast import MIN_WEEKS, WINDOW, backtest, forecast
from pipeline.transform import build_marts, daily_kpis, weekly_kpis

TODAY = date(2026, 12, 2)            # a Wednesday
THIS_WEEK = date(2026, 11, 30)       # its Monday


def weeks_frame(active, posts, current=None):
    """Complete weeks ending last week, plus an optional in-progress current week."""
    n = len(active)
    rows = [{"week": THIS_WEEK - timedelta(weeks=n - i), "active_users": a, "posts": p, "complete": True}
            for i, (a, p) in enumerate(zip(active, posts))]
    if current is not None:
        rows.append({"week": THIS_WEEK, "active_users": current[0], "posts": current[1], "complete": False})
    return pd.DataFrame(rows)


def test_perfect_trend_is_recovered():
    wk = weeks_frame([10, 12, 14, 16, 18, 20], [5, 10, 15, 20, 25, 30], current=(3, 2))
    fc = forecast(wk, TODAY).set_index(["metric", "horizon"])
    assert fc.loc[("active_users", 1), "predicted"] == pytest.approx(22)   # this week
    assert fc.loc[("active_users", 2), "predicted"] == pytest.approx(24)   # next week
    assert fc.loc[("posts", 2), "predicted"] == pytest.approx(40)
    assert fc.loc[("posts", 2), "slope"] == pytest.approx(5)
    # a perfect line has no residual spread, so the interval collapses onto it
    assert fc.loc[("posts", 2), "lower"] == pytest.approx(40) == fc.loc[("posts", 2), "upper"]
    assert fc.loc[("posts", 2), "target_week"] == THIS_WEEK + timedelta(days=7)
    assert set(fc["weeks_used"]) == {6}


def test_interval_contains_prediction_and_widens_further_out():
    wk = weeks_frame([10, 15, 11, 18, 14, 20], [8, 3, 12, 6, 14, 9])
    fc = forecast(wk, TODAY)
    assert ((fc["lower"] <= fc["predicted"]) & (fc["predicted"] <= fc["upper"])).all()
    a = fc[fc["metric"] == "active_users"].set_index("horizon")
    assert a.loc[2, "upper"] - a.loc[2, "lower"] > a.loc[1, "upper"] - a.loc[1, "lower"]


def test_falling_trend_never_goes_below_zero():
    fc = forecast(weeks_frame([40, 30, 20, 10, 2], [20, 15, 10, 5, 1]), TODAY)
    assert (fc[["predicted", "lower", "upper"]] >= 0).all().all()
    assert fc.loc[(fc["metric"] == "posts") & (fc["horizon"] == 2), "predicted"].item() == 0


def test_too_little_history_gives_no_forecast():
    wk = weeks_frame([5] * (MIN_WEEKS - 1), [3] * (MIN_WEEKS - 1), current=(9, 9))
    assert forecast(wk, TODAY).empty


def test_current_week_is_not_used_to_fit():
    base = weeks_frame([10, 12, 14, 16], [4, 4, 4, 4], current=(1, 0))
    spiky = weeks_frame([10, 12, 14, 16], [4, 4, 4, 4], current=(999, 999))
    assert forecast(base, TODAY)["predicted"].tolist() == forecast(spiky, TODAY)["predicted"].tolist()


def test_only_the_last_window_weeks_are_used():
    n = WINDOW + 5
    fc = forecast(weeks_frame([100] * 5 + [10] * WINDOW, [1] * n), TODAY)
    assert set(fc["weeks_used"]) == {WINDOW}
    assert fc.loc[fc["metric"] == "active_users", "predicted"].tolist() == pytest.approx([10, 10])


def test_backtest_beats_naive_on_a_steady_trend():
    mae, naive = backtest(pd.Series([10, 20, 30, 40, 50, 60, 70]).to_numpy(dtype=float))
    assert mae == pytest.approx(0, abs=1e-9) and naive == pytest.approx(10)


def ts(s):
    return pd.Timestamp(s, tz="Asia/Kolkata").tz_convert("UTC")


def test_weekly_active_users_are_distinct_not_summed():
    users = pd.DataFrame({"id": [1, 2], "date_joined": [ts("2026-11-23 09:00")] * 2, "is_active": True,
                          "signup_method": "email", "last_login": pd.NaT, "is_staff": False})
    # user 1 posts on three days of the same week, user 2 once
    posts = pd.DataFrame({"id": [10, 11, 12, 13], "author_id": [1, 1, 1, 2], "domain": "physical",
                          "created_at": [ts("2026-11-23 10:00"), ts("2026-11-24 10:00"), ts("2026-11-26 10:00"),
                                         ts("2026-12-01 10:00")], "has_photo": False, "has_chart": False})
    empty = lambda cols: pd.DataFrame({c: pd.Series(dtype="object") for c in cols})
    raw = {"users": users, "posts": posts,
           "reactions": empty(["id", "post_id", "user_id", "kind", "created_at"]),
           "questions": empty(["id", "post_id", "asker_id", "created_at", "answered_at"]),
           "follows": empty(["id", "follower_id", "following_id", "created_at"]),
           "reports": empty(["id", "post_id", "resolved", "created_at"])}
    daily = daily_kpis(raw, TODAY)
    wk = weekly_kpis(raw, daily, TODAY).set_index("week")
    assert wk.loc[date(2026, 11, 23), "active_users"] == 1          # one person, three active days
    assert daily["active_users"].iloc[:7].sum() == 3                # what summing days would wrongly give
    assert wk.loc[date(2026, 11, 23), "posts"] == 3
    assert bool(wk.loc[date(2026, 11, 23), "complete"]) and not bool(wk.loc[THIS_WEEK, "complete"])
    marts = build_marts(raw, TODAY)
    assert marts["weekly_forecast"].empty                           # only one complete week
    assert run_checks(raw, marts, TODAY) == []


def test_checks_catch_a_broken_forecast():
    wk = weeks_frame([10, 12, 14, 16, 18], [5, 6, 7, 8, 9])
    fc = forecast(wk, TODAY)
    fc.loc[0, "lower"] = fc.loc[0, "predicted"] + 1
    marts = {"daily_kpis": pd.DataFrame(), "weekly_kpis": pd.DataFrame(), "weekly_forecast": fc,
             "activation_funnel": pd.DataFrame({"users": [0]})}
    raw = {t: pd.DataFrame(columns=cols) for t, cols in {
        "users": ["id", "date_joined", "last_login", "is_active", "is_staff", "signup_method"],
        "posts": ["id", "author_id", "domain", "created_at", "has_photo", "has_chart"],
        "reactions": ["id", "post_id", "user_id", "kind", "created_at"],
        "questions": ["id", "post_id", "asker_id", "created_at", "answered_at"],
        "follows": ["id", "follower_id", "following_id", "created_at"],
        "reports": ["id", "post_id", "resolved", "created_at"]}.items()}
    problems = run_checks(raw, marts, TODAY)
    assert "weekly_forecast: prediction outside its own interval" in problems
