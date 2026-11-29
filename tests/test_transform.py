"""Tests for the transforms and checks, on small hand-made data (no database needed)."""
from datetime import date

import pandas as pd
import pytest

from pipeline.checks import run_checks
from pipeline.transform import (activation_funnel, activity_heatmap, build_marts, daily_kpis,
                                totals, weekly_retention)

TODAY = date(2026, 11, 29)  # a Sunday


def ts(s):  # India-time string -> UTC timestamp, like the database returns
    return pd.Timestamp(s, tz="Asia/Kolkata").tz_convert("UTC")


@pytest.fixture
def raw():
    users = pd.DataFrame([
        # id, joined (India time), active, method
        (1, ts("2026-11-16 10:00"), True, "email"),     # week of Nov 16
        (2, ts("2026-11-17 09:00"), True, "google"),    # week of Nov 16
        (3, ts("2026-11-24 23:30"), True, "email"),     # week of Nov 23
        (4, ts("2026-11-25 12:00"), False, "email"),    # banned
    ], columns=["id", "date_joined", "is_active", "signup_method"])
    users["last_login"] = pd.NaT
    users["is_staff"] = False
    posts = pd.DataFrame([
        (10, 1, "physical", ts("2026-11-16 18:00")),
        (11, 1, "academic", ts("2026-11-24 07:00")),    # user 1 again, a later week
        (12, 2, "social", ts("2026-11-29 00:30")),      # 00:30 India time = still Nov 29 locally
        (13, 3, "physical", ts("2026-11-29 21:00")),
    ], columns=["id", "author_id", "domain", "created_at"])
    posts["has_photo"] = False
    posts["has_chart"] = False
    reactions = pd.DataFrame([(20, 10, 3, "inspired", ts("2026-11-24 08:00"))],
                             columns=["id", "post_id", "user_id", "kind", "created_at"])
    questions = pd.DataFrame([(30, 10, 2, ts("2026-11-17 10:00"), ts("2026-11-18 10:00"))],
                             columns=["id", "post_id", "asker_id", "created_at", "answered_at"])
    follows = pd.DataFrame([(40, 2, 1, ts("2026-11-17 11:00"))],
                           columns=["id", "follower_id", "following_id", "created_at"])
    reports = pd.DataFrame([(50, 12, False, ts("2026-11-29 01:00"))],
                           columns=["id", "post_id", "resolved", "created_at"])
    return {"users": users, "posts": posts, "reactions": reactions,
            "questions": questions, "follows": follows, "reports": reports}


def row(df, day):
    return df.set_index("day").loc[date.fromisoformat(day)]


def test_daily_kpis_counts_by_india_day(raw):
    k = daily_kpis(raw, TODAY)
    assert k["day"].min() == date(2026, 11, 16) and k["day"].max() == TODAY
    assert len(k) == 14                                  # every day, including quiet ones
    assert k["posts"].sum() == 4
    today = row(k, "2026-11-29")
    assert today["posts"] == 2 and today["posts_social"] == 1 and today["posts_physical"] == 1
    assert today["posters"] == 2
    assert row(k, "2026-11-17")["new_users_google"] == 1
    assert row(k, "2026-11-18")["answers"] == 1
    assert row(k, "2026-11-20")["posts"] == 0           # a quiet day is 0, not missing


def test_active_users_counts_each_person_once_per_day(raw):
    k = daily_kpis(raw, TODAY)
    # Nov 17: user 2 asked a question AND followed someone -> 1 active user
    assert row(k, "2026-11-17")["active_users"] == 1
    # Nov 24: user 1 posted, user 3 reacted -> 2
    assert row(k, "2026-11-24")["active_users"] == 2


def test_heatmap_is_full_grid_in_india_time(raw):
    h = activity_heatmap(raw["posts"])
    assert len(h) == 7 * 24 and h["posts"].sum() == 4
    sunday = h[(h["weekday"] == 6)]
    assert sunday.set_index("hour").loc[0, "posts"] == 1  # 00:30 India time, not 19:00 UTC Saturday
    assert sunday.set_index("hour").loc[21, "posts"] == 1


def test_funnel_ignores_banned_users_and_only_narrows(raw):
    f = activation_funnel(raw["users"], raw["posts"]).set_index("step")["users"]
    assert f.tolist() == [3, 3, 1, 1]   # 3 active users; all posted; only user 1 posted twice, in 2 weeks


def test_weekly_retention(raw):
    r = weekly_retention(raw, TODAY).set_index(["cohort_week", "week_n"])
    nov16, nov23 = date(2026, 11, 16), date(2026, 11, 23)
    assert r.loc[(nov16, 0), "cohort_size"] == 2
    assert r.loc[(nov16, 0), "retained"] == 2          # users 1 and 2 both active in their first week
    assert r.loc[(nov16, 1), "retained"] == 2          # user 1 posted, user 2 posted (Nov 29)
    assert r.loc[(nov23, 0), "cohort_size"] == 2       # users 3 and 4
    assert (nov16, 2) not in r.index                   # that week hasn't happened yet


def test_totals(raw):
    t = dict(zip(*totals(raw).T.values))
    assert t["total_users"] == 3 and t["google_users"] == 1
    assert t["answered_questions"] == 1 and t["open_reports"] == 1


def test_checks_pass_on_good_data(raw):
    assert run_checks(raw, build_marts(raw, TODAY), TODAY) == []


def test_checks_catch_bad_data(raw):
    raw["posts"].loc[len(raw["posts"])] = (14, 99, "cooking", ts("2026-11-29 10:00"), False, False)
    problems = run_checks(raw, build_marts(raw, TODAY), TODAY)
    assert any("unexpected values" in p for p in problems)        # domain "cooking"
    assert any("do not exist" in p for p in problems)             # author 99


def test_empty_platform_does_not_crash():
    cols = {
        "users": ["id", "date_joined", "last_login", "is_active", "is_staff", "signup_method"],
        "posts": ["id", "author_id", "domain", "created_at", "has_photo", "has_chart"],
        "reactions": ["id", "post_id", "user_id", "kind", "created_at"],
        "questions": ["id", "post_id", "asker_id", "created_at", "answered_at"],
        "follows": ["id", "follower_id", "following_id", "created_at"],
        "reports": ["id", "post_id", "resolved", "created_at"],
    }
    raw = {k: pd.DataFrame(columns=v) for k, v in cols.items()}
    marts = build_marts(raw, TODAY)
    assert marts["daily_kpis"]["posts"].sum() == 0
    assert run_checks(raw, marts, TODAY) == []
