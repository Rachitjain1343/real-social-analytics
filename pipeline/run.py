"""Run the whole pipeline once:  python -m pipeline.run

1. log the run as "running" (in its own transaction, so it is kept even if the run fails)
2. EXTRACT new and changed rows into the raw layer
3. TRANSFORM the raw layer into marts
4. CHECK data quality; stop if anything is wrong
5. LOAD the marts and today's snapshot
Steps 2-5 share one transaction: a failure rolls everything back.
"""
import sys
import time
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import text

from .checks import run_checks
from .db import TIMEZONE, engine
from .extract import EVENT_TABLES, FULL_TABLES, extract
from .load import load_marts, snapshot
from .transform import build_marts


def read_raw(conn) -> dict[str, pd.DataFrame]:
    return {t: pd.read_sql(text(f"select * from analytics.raw_{t}"), conn) for t in FULL_TABLES + EVENT_TABLES}


def main() -> int:
    eng = engine()
    started = datetime.now(timezone.utc)
    t0 = time.monotonic()
    with eng.begin() as conn:
        run_id = conn.execute(text(
            "insert into analytics.etl_runs (started_at, status) values (:s, 'running') returning id"),
            {"s": started}).scalar()

    try:
        with eng.begin() as conn:
            result = extract(conn)
            raw = read_raw(conn)
            today = pd.Timestamp.now(tz=TIMEZONE).date()
            marts = build_marts(raw, today)
            problems = run_checks(raw, marts, today)
            if problems:
                raise DataQualityError(problems)
            load_marts(conn, marts)
            snapshot(conn, marts["totals"], today)
    except Exception as exc:
        checks = "; ".join(exc.problems) if isinstance(exc, DataQualityError) else None
        with eng.begin() as conn:
            conn.execute(text(
                "update analytics.etl_runs set finished_at = now(), status = 'failed', "
                "checks_failed = :c, error = :e where id = :id"),
                {"c": checks, "e": f"{type(exc).__name__}: {exc}"[:2000], "id": run_id})
        print(f"Run {run_id} FAILED: {exc}", file=sys.stderr)
        return 1

    with eng.begin() as conn:
        conn.execute(text(
            "update analytics.etl_runs set finished_at = now(), status = 'success', "
            "rows_extracted = :n, rows_deleted = :d where id = :id"),
            {"n": result.total_new, "d": result.total_deleted, "id": run_id})
    print(f"Run {run_id} OK in {time.monotonic() - t0:.1f}s: "
          f"read {result.total_new} rows ({result.new_rows}), removed {result.total_deleted} deleted rows")
    return 0


class DataQualityError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("data quality checks failed: " + "; ".join(problems))
        self.problems = problems


if __name__ == "__main__":
    sys.exit(main())
