"""TRANSFORM: turn the raw tables into the marts the dashboard reads.

Every function here is pure pandas (DataFrames in, DataFrames out), so it can be
tested without a database. Times are converted to India time before grouping by
day, week or hour, because that is what "today" means in the app.
"""
from datetime import date

import pandas as pd

from .db import TIMEZONE
from .forecast import forecast

DOMAINS = ["physical", "academic", "social"]
RETENTION_WEEKS = 8


def _local(ts: pd.Series) -> pd.Series:
    ts = pd.to_datetime(ts, utc=True)
    return ts.dt.tz_convert(TIMEZONE)


def _day(ts: pd.Series) -> pd.Series:
    return _local(ts).dt.date


def _week(ts: pd.Series) -> pd.Series:
    local = _local(ts)
    return (local.dt.normalize() - pd.to_timedelta(local.dt.day_of_week, unit="D")).dt.date


def activity_events(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per (user, time) for anything that counts as being active."""
    parts = [
        raw["posts"][["author_id", "created_at"]].rename(columns={"author_id": "user_id"}),
        raw["reactions"][["user_id", "created_at"]],
        raw["questions"][["asker_id", "created_at"]].rename(columns={"asker_id": "user_id"}),
        raw["follows"][["follower_id", "created_at"]].rename(columns={"follower_id": "user_id"}),
    ]
    parts = [p for p in parts if not p.empty]
    if not parts:
        return pd.DataFrame({"user_id": pd.Series(dtype="int64"), "created_at": pd.Series(dtype="datetime64[ns, UTC]")})
    return pd.concat(parts, ignore_index=True)


def _count_by_day(df: pd.DataFrame, col: str = "created_at") -> pd.Series:
    if df.empty:
        return pd.Series(dtype="int64")
    d = df[col].dropna()
    return _day(d).value_counts()


def daily_kpis(raw: dict[str, pd.DataFrame], today: date) -> pd.DataFrame:
    users, posts = raw["users"], raw["posts"]
    starts = [s for s in [
        _day(users["date_joined"]).min() if not users.empty else None,
        _day(posts["created_at"]).min() if not posts.empty else None,
    ] if s is not None]
    first = min(starts) if starts else today
    days = pd.date_range(first, today, freq="D").date
    out = pd.DataFrame({"day": days})

    def put(name: str, counts: pd.Series):
        out[name] = out["day"].map(counts).fillna(0).astype(int)

    put("new_users", _count_by_day(users, "date_joined"))
    put("new_users_google", _count_by_day(users[users["signup_method"] == "google"], "date_joined"))

    events = activity_events(raw)
    if events.empty:
        out["active_users"] = 0
    else:
        ev = events.assign(day=_day(events["created_at"]))
        put("active_users", ev.groupby("day")["user_id"].nunique())

    put("posts", _count_by_day(posts))
    for d in DOMAINS:
        put(f"posts_{d}", _count_by_day(posts[posts["domain"] == d]))
    if posts.empty:
        out["posters"] = 0
    else:
        put("posters", posts.assign(day=_day(posts["created_at"])).groupby("day")["author_id"].nunique())
    put("reactions", _count_by_day(raw["reactions"]))
    put("questions", _count_by_day(raw["questions"]))
    put("answers", _count_by_day(raw["questions"], "answered_at"))
    put("follows", _count_by_day(raw["follows"]))
    put("reports", _count_by_day(raw["reports"]))
    return out


def activity_heatmap(posts: pd.DataFrame) -> pd.DataFrame:
    grid = pd.MultiIndex.from_product([range(7), range(24)], names=["weekday", "hour"])
    if posts.empty:
        counts = pd.Series(0, index=grid)
    else:
        local = _local(posts["created_at"])
        counts = pd.DataFrame({"weekday": local.dt.day_of_week, "hour": local.dt.hour}).value_counts()
        counts = counts.reindex(grid, fill_value=0)
    return counts.rename("posts").reset_index().astype(int)


def activation_funnel(users: pd.DataFrame, posts: pd.DataFrame) -> pd.DataFrame:
    active = users.loc[users["is_active"].astype(bool)]
    ids = set(active["id"])
    mine = posts[posts["author_id"].isin(ids)]
    per_user = mine.groupby("author_id").size()
    weeks = (mine.assign(week=_week(mine["created_at"])).groupby("author_id")["week"].nunique()
             if not mine.empty else pd.Series(dtype="int64"))
    rows = [
        (1, "Signed up", len(ids)),
        (2, "Posted once", int((per_user >= 1).sum())),
        (3, "Posted twice", int((per_user >= 2).sum())),
        (4, "Posted in 2+ weeks", int((weeks >= 2).sum())),
    ]
    return pd.DataFrame(rows, columns=["step", "label", "users"])


def weekly_retention(raw: dict[str, pd.DataFrame], today: date) -> pd.DataFrame:
    users = raw["users"]
    cols = ["cohort_week", "week_n", "cohort_size", "retained"]
    if users.empty:
        return pd.DataFrame(columns=cols)
    cohorts = pd.DataFrame({"user_id": users["id"], "cohort_week": _week(users["date_joined"])})
    events = activity_events(raw)
    active_weeks = (pd.DataFrame({"user_id": events["user_id"], "week": _week(events["created_at"])})
                    .drop_duplicates() if not events.empty else pd.DataFrame(columns=["user_id", "week"]))
    this_week = _week(pd.Series([pd.Timestamp(today, tz=TIMEZONE)])).iloc[0]

    rows = []
    for cohort_week, members in cohorts.groupby("cohort_week"):
        size = len(members)
        member_weeks = active_weeks[active_weeks["user_id"].isin(members["user_id"])]
        max_n = min(RETENTION_WEEKS, (this_week - cohort_week).days // 7)
        for n in range(max_n + 1):
            wk = cohort_week + pd.Timedelta(weeks=n)
            retained = member_weeks.loc[member_weeks["week"] == wk, "user_id"].nunique()
            rows.append((cohort_week, n, size, int(retained)))
    return pd.DataFrame(rows, columns=cols)


def weekly_kpis(raw: dict[str, pd.DataFrame], daily: pd.DataFrame, today: date) -> pd.DataFrame:
    """One row per week (Monday, India time): distinct active users and posts.
    Weekly active users are counted from the events, not summed from days, so a
    person active on 5 days counts once. `complete` is False for the current week."""
    cols = ["week", "active_users", "posts", "complete"]
    if daily.empty:
        return pd.DataFrame(columns=cols)
    days = pd.Series(pd.to_datetime(daily["day"]))
    weeks = (days - pd.to_timedelta(days.dt.day_of_week, unit="D")).dt.date
    out = pd.DataFrame({"week": sorted(set(weeks))})
    posts = daily.assign(week=weeks.values).groupby("week")["posts"].sum()
    out["posts"] = out["week"].map(posts).fillna(0).astype(int)
    events = activity_events(raw)
    if events.empty:
        out["active_users"] = 0
    else:
        wau = events.assign(week=_week(events["created_at"])).groupby("week")["user_id"].nunique()
        out["active_users"] = out["week"].map(wau).fillna(0).astype(int)
    this_week = today - pd.Timedelta(days=today.weekday())
    out["complete"] = out["week"] < this_week
    return out[cols]


def totals(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    users = raw["users"]
    active = users.loc[users["is_active"].astype(bool)]
    values = {
        "total_users": len(active),
        "google_users": int((active["signup_method"] == "google").sum()) if not active.empty else 0,
        "total_posts": len(raw["posts"]),
        "total_reactions": len(raw["reactions"]),
        "total_questions": len(raw["questions"]),
        "answered_questions": int(raw["questions"]["answered_at"].notna().sum()) if not raw["questions"].empty else 0,
        "total_follows": len(raw["follows"]),
        "open_reports": int((~raw["reports"]["resolved"]).sum()) if not raw["reports"].empty else 0,
    }
    return pd.DataFrame({"metric": list(values), "value": list(values.values())})


def build_marts(raw: dict[str, pd.DataFrame], today: date) -> dict[str, pd.DataFrame]:
    daily = daily_kpis(raw, today)
    weekly = weekly_kpis(raw, daily, today)
    return {
        "daily_kpis": daily,
        "weekly_kpis": weekly,
        "weekly_forecast": forecast(weekly, today),
        "activity_heatmap": activity_heatmap(raw["posts"]),
        "activation_funnel": activation_funnel(raw["users"], raw["posts"]),
        "weekly_retention": weekly_retention(raw, today),
        "totals": totals(raw),
    }
