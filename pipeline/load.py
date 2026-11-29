"""LOAD: replace each mart with its freshly built version, and record today's totals.

Marts are rebuilt in full on every run (cheap at this size), inside the same
transaction as the extract. So a run either fully succeeds or changes nothing,
and running it twice gives the same result (idempotent).
"""
from datetime import date

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Connection


def _replace(conn: Connection, table: str, df: pd.DataFrame) -> None:
    conn.execute(text(f"delete from analytics.{table}"))
    if df.empty:
        return
    cols = list(df.columns)
    conn.execute(
        text(f"insert into analytics.{table} ({', '.join(cols)}) values ({', '.join(':' + c for c in cols)})"),
        df.astype(object).where(df.notna(), None).to_dict("records"),
    )


def load_marts(conn: Connection, marts: dict[str, pd.DataFrame]) -> None:
    for table, df in marts.items():
        _replace(conn, table, df)


def snapshot(conn: Connection, totals: pd.DataFrame, today: date) -> None:
    """Save today's totals once and keep updating them until the day ends. Past days
    are never touched, so history stays put even when accounts are deleted."""
    t = dict(zip(totals["metric"], totals["value"]))
    conn.execute(text(
        "insert into analytics.daily_snapshots (day, total_users, total_posts, total_follows, taken_at) "
        "values (:day, :u, :p, :f, now()) "
        "on conflict (day) do update set total_users = excluded.total_users, total_posts = excluded.total_posts, "
        "total_follows = excluded.total_follows, taken_at = now()"),
        {"day": today, "u": int(t["total_users"]), "p": int(t["total_posts"]), "f": int(t["total_follows"])})
