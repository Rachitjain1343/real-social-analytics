"""One-time database setup (run locally, by the owner):  python scripts/setup_db.py

Needs ADMIN_DATABASE_URL in .env (the app's main Supabase URL). It:
  1. applies sql/*.sql in order (views, analytics schema, roles),
  2. gives the two roles strong random passwords (or the ones already in .env),
  3. writes PIPELINE_DATABASE_URL and DASHBOARD_DATABASE_URL into .env.
Safe to run again. The admin URL is only ever used here, never by the pipeline.
"""
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"
load_dotenv(ENV)

# Windows with Smart App Control: use a trusted libpq.dll instead of psycopg-binary's
if os.getenv("LIBPQ_DIR"):
    os.environ["PATH"] = os.environ["LIBPQ_DIR"] + os.pathsep + os.environ.get("PATH", "")
import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402


def set_env(key: str, value: str) -> None:
    text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    line = f"{key}={value}"
    if re.search(rf"^{key}=.*$", text, flags=re.M):
        text = re.sub(rf"^{key}=.*$", lambda _: line, text, flags=re.M)
    else:
        text = text.rstrip("\n") + ("\n" if text else "") + line + "\n"
    ENV.write_text(text, encoding="utf-8")


def role_url(admin_url: str, role: str, password: str) -> str:
    u = urlsplit(admin_url)
    # Supabase's pooler wants "<role>.<project-ref>" as the user name
    project = u.username.split(".", 1)[1] if "." in (u.username or "") else ""
    user = f"{role}.{project}" if project else role
    return f"postgresql://{user}:{quote(password, safe='')}@{u.hostname}:{u.port}{u.path}"


def main() -> int:
    admin = os.getenv("ADMIN_DATABASE_URL", "").strip()
    if not admin:
        print("Set ADMIN_DATABASE_URL in .env first.", file=sys.stderr)
        return 1
    passwords = {
        "etl_pipeline": os.getenv("ETL_PIPELINE_PASSWORD") or secrets.token_urlsafe(32),
        "dashboard_reader": os.getenv("DASHBOARD_READER_PASSWORD") or secrets.token_urlsafe(32),
    }
    with psycopg.connect(admin, autocommit=True, prepare_threshold=None) as conn:
        for f in sorted((ROOT / "sql").glob("*.sql")):
            conn.execute(f.read_text(encoding="utf-8"))
            print(f"applied {f.name}")
        for role, pw in passwords.items():
            conn.execute(sql.SQL("alter role {} with password {}").format(
                sql.Identifier(role), sql.Literal(pw)))
        print("role passwords set")

    set_env("ETL_PIPELINE_PASSWORD", passwords["etl_pipeline"])
    set_env("DASHBOARD_READER_PASSWORD", passwords["dashboard_reader"])
    set_env("PIPELINE_DATABASE_URL", role_url(admin, "etl_pipeline", passwords["etl_pipeline"]))
    set_env("DASHBOARD_DATABASE_URL", role_url(admin, "dashboard_reader", passwords["dashboard_reader"]))
    print("wrote PIPELINE_DATABASE_URL and DASHBOARD_DATABASE_URL to .env")
    return 0


if __name__ == "__main__":
    sys.exit(main())
