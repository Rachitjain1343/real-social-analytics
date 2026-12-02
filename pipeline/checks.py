"""Data-quality checks. If any fails, the run stops before touching the marts,
so the dashboard keeps showing the last good data instead of wrong data."""
from datetime import date, datetime, timedelta, timezone

import pandas as pd

ALLOWED = {
    "posts.domain": {"physical", "academic", "social"},
    "reactions.kind": {"inspired", "tries"},
    "users.signup_method": {"email", "google"},
}


def run_checks(raw: dict[str, pd.DataFrame], marts: dict[str, pd.DataFrame], today: date) -> list[str]:
    problems = []
    soon = datetime.now(timezone.utc) + timedelta(minutes=10)  # small clock-skew allowance

    for name, df in raw.items():
        if df["id"].duplicated().any():
            problems.append(f"{name}: duplicate ids")
        ts_col = "date_joined" if name == "users" else "created_at"
        if not df.empty and (pd.to_datetime(df[ts_col], utc=True) > soon).any():
            problems.append(f"{name}: rows dated in the future")
        if df.drop(columns=[c for c in ("last_login", "answered_at") if c in df]).isna().any().any():
            problems.append(f"{name}: missing required values")

    for key, allowed in ALLOWED.items():
        table, col = key.split(".")
        bad = set(raw[table][col].dropna().unique()) - allowed
        if bad:
            problems.append(f"{key}: unexpected values {sorted(bad)}")

    user_ids = set(raw["users"]["id"])
    for table, col in [("posts", "author_id"), ("reactions", "user_id"), ("questions", "asker_id"),
                       ("follows", "follower_id"), ("follows", "following_id")]:
        orphans = (~raw[table][col].isin(user_ids)).sum()
        if orphans:
            problems.append(f"{table}.{col}: {orphans} rows point to users that do not exist")

    kpis = marts["daily_kpis"]
    if not kpis.empty:
        if kpis["posts"].sum() != len(raw["posts"]):
            problems.append("daily_kpis: post count does not match raw posts")
        if (kpis[["posts_physical", "posts_academic", "posts_social"]].sum(axis=1) != kpis["posts"]).any():
            problems.append("daily_kpis: posts by area do not add up to total posts")
        if kpis["day"].max() != today:
            problems.append("daily_kpis: does not reach today")
    weekly = marts["weekly_kpis"]
    if not weekly.empty and weekly["posts"].sum() != len(raw["posts"]):
        problems.append("weekly_kpis: post count does not match raw posts")
    if not weekly.empty and not kpis.empty:
        if (weekly["active_users"] < 0).any() or weekly["week"].duplicated().any():
            problems.append("weekly_kpis: negative counts or duplicate weeks")
    fc = marts["weekly_forecast"]
    if not fc.empty:
        if (fc[["predicted", "lower", "upper"]] < 0).any().any():
            problems.append("weekly_forecast: negative prediction")
        if ((fc["lower"] > fc["predicted"]) | (fc["predicted"] > fc["upper"])).any():
            problems.append("weekly_forecast: prediction outside its own interval")
        if fc[["predicted", "lower", "upper"]].isna().any().any():
            problems.append("weekly_forecast: missing values")
    funnel = marts["activation_funnel"]["users"].tolist()
    if funnel != sorted(funnel, reverse=True):
        problems.append("activation_funnel: a later step has more users than an earlier one")
    return problems
