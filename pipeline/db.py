"""Database connections. All settings come from environment variables (.env locally,
GitHub Secrets in Actions), never from code."""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

load_dotenv()

# Windows with Smart App Control: use a trusted libpq.dll instead of psycopg-binary's
if os.getenv("LIBPQ_DIR"):
    os.environ["PATH"] = os.environ["LIBPQ_DIR"] + os.pathsep + os.environ.get("PATH", "")

TIMEZONE = "Asia/Kolkata"  # Real Social's "day" is the Indian calendar day


def _url(name: str) -> str:
    url = os.getenv(name, "").strip()
    if not url:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    # SQLAlchemy needs the driver name; Supabase gives plain postgresql:// URLs
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def engine(name: str = "PIPELINE_DATABASE_URL") -> Engine:
    # Supabase's transaction pooler (port 6543) cannot keep prepared statements
    return create_engine(_url(name), pool_pre_ping=True,
                         connect_args={"prepare_threshold": None, "connect_timeout": 15})
