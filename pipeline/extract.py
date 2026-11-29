"""EXTRACT: copy new source rows into the raw layer.

- Event tables (posts, reactions, questions, follows, reports) only grow, so we
  fetch rows with an id above the highest id we already have (a "watermark"),
  plus the last hour of rows as a safety overlap.
- Users change (last_login, banned), so the small users table is re-read in full.
- Rows deleted in the app (deleted accounts or posts) are found by comparing ids
  and removed from the raw layer, so the marts never count deleted data.
"""
from dataclasses import dataclass, field

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Connection

EVENT_TABLES = ["posts", "reactions", "questions", "follows", "reports"]
FULL_TABLES = ["users"]


@dataclass
class ExtractResult:
    new_rows: dict = field(default_factory=dict)
    deleted_rows: dict = field(default_factory=dict)

    @property
    def total_new(self):
        return sum(self.new_rows.values())

    @property
    def total_deleted(self):
        return sum(self.deleted_rows.values())


def _columns(conn: Connection, table: str) -> list[str]:
    rows = conn.execute(text(
        "select column_name from information_schema.columns "
        "where table_schema = 'analytics' and table_name = :t order by ordinal_position"),
        {"t": f"raw_{table}"})
    return [r[0] for r in rows]


def _upsert(conn: Connection, table: str, df: pd.DataFrame) -> None:
    if df.empty:
        return
    cols = _columns(conn, table)
    df = df[cols]
    col_list = ", ".join(cols)
    params = ", ".join(f":{c}" for c in cols)
    updates = ", ".join(f"{c} = excluded.{c}" for c in cols if c != "id")
    conn.execute(
        text(f"insert into analytics.raw_{table} ({col_list}) values ({params}) "
             f"on conflict (id) do update set {updates}"),
        df.astype(object).where(df.notna(), None).to_dict("records"),
    )


def _remove_deleted(conn: Connection, table: str) -> int:
    result = conn.execute(text(
        f"delete from analytics.raw_{table} r "
        f"where not exists (select 1 from etl_src.{table} s where s.id = r.id)"))
    return result.rowcount or 0


def extract(conn: Connection) -> ExtractResult:
    out = ExtractResult()
    for table in FULL_TABLES:
        df = pd.read_sql(text(f"select * from etl_src.{table}"), conn)
        _upsert(conn, table, df)
        out.new_rows[table] = len(df)
        out.deleted_rows[table] = _remove_deleted(conn, table)

    for table in EVENT_TABLES:
        watermark = conn.execute(text(f"select coalesce(max(id), 0) from analytics.raw_{table}")).scalar()
        # The 1-hour overlap catches rows whose transaction committed after a
        # higher id was already read; the upsert makes re-reading them harmless.
        df = pd.read_sql(text(f"select * from etl_src.{table} "
                              f"where id > :w or created_at >= now() - interval '1 hour' order by id"),
                         conn, params={"w": watermark})
        _upsert(conn, table, df)
        out.new_rows[table] = len(df)
        out.deleted_rows[table] = _remove_deleted(conn, table)

    # Answers and report resolutions change existing rows, so refresh those columns too
    conn.execute(text(
        "update analytics.raw_questions r set answered_at = s.answered_at "
        "from etl_src.questions s where s.id = r.id and r.answered_at is distinct from s.answered_at"))
    conn.execute(text(
        "update analytics.raw_reports r set resolved = s.resolved "
        "from etl_src.reports s where s.id = r.id and r.resolved is distinct from s.resolved"))
    return out
