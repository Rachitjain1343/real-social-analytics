"""Shared data access and chart style for the dashboard pages."""
import os
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text

# ---------- Colours (validated with the dataviz palette checker on the light surface)
DOMAINS = ["physical", "academic", "social"]
DOMAIN_NAMES = {"physical": "Physical", "academic": "Academic", "social": "Social"}
DOMAIN_COLORS = {"physical": "#D9482B", "academic": "#3553D1", "social": "#B57A00"}  # the app's own colours
SEQ_BLUE = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]  # sequential ramp
ORDINAL_BLUE = ["#84b9f3", "#519ced", "#2370cd", "#0f4a96"]                              # funnel steps
INK, INK_2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SINGLE = "#2370cd"  # one-series charts


def chart_theme():
    return {"config": {
        "background": "#ffffff",
        "view": {"stroke": None},
        "font": "Inter, system-ui, sans-serif",
        "axis": {"labelColor": INK_2, "titleColor": INK_2, "gridColor": GRID, "gridDash": [],
                 "domainColor": AXIS, "tickColor": AXIS, "labelFontSize": 11, "titleFontSize": 11,
                 "titleFontWeight": 500},
        "axisX": {"grid": False},
        "legend": {"labelColor": INK_2, "titleColor": INK_2, "orient": "top", "symbolType": "square"},
        "title": {"color": INK, "fontSize": 14, "anchor": "start", "fontWeight": 600},
        "bar": {"cornerRadiusTopLeft": 4, "cornerRadiusTopRight": 4},
        "line": {"strokeWidth": 2, "strokeCap": "round", "strokeJoin": "round"},
    }}


alt.themes.register("real_social", chart_theme)
alt.themes.enable("real_social")


# ---------- Database (read-only role; URL from Streamlit secrets or .env)
@st.cache_resource
def _engine():
    url = ""
    try:
        url = st.secrets.get("DASHBOARD_DATABASE_URL", "")
    except Exception:  # no secrets file locally
        pass
    if not url:
        from dotenv import load_dotenv
        load_dotenv()
        if os.getenv("LIBPQ_DIR"):  # Windows + Smart App Control
            os.environ["PATH"] = os.environ["LIBPQ_DIR"] + os.pathsep + os.environ.get("PATH", "")
        url = os.getenv("DASHBOARD_DATABASE_URL", "")
    if not url:
        st.error("DASHBOARD_DATABASE_URL is not set (Streamlit secrets or .env).")
        st.stop()
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(url, pool_pre_ping=True, connect_args={"prepare_threshold": None})


@st.cache_data(ttl=60, show_spinner=False)
def query(sql: str, params: dict | None = None) -> pd.DataFrame:
    with _engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params or {})


def live_now() -> pd.Series:
    with _engine().connect() as conn:  # not cached: this is the "right now" panel
        return pd.read_sql(text("select * from analytics.live_now"), conn).iloc[0]


# ---------- Shared filter (one row, above everything)
RANGES = {"Last 7 days": 7, "Last 30 days": 30, "Last 90 days": 90, "All time": None}


def date_range() -> tuple[date, date, int | None]:
    choice = st.segmented_control("Date range", list(RANGES), default="Last 30 days",
                                  key="range", label_visibility="collapsed") or "Last 30 days"
    days = RANGES[choice]
    end = pd.Timestamp.now(tz="Asia/Kolkata").date()
    start = end - timedelta(days=days - 1) if days else date(2000, 1, 1)
    return start, end, days


def kpis(start: date, end: date) -> pd.DataFrame:
    df = query("select * from analytics.daily_kpis where day between :s and :e order by day",
               {"s": start, "e": end})
    df["day"] = pd.to_datetime(df["day"])
    return df


def freshness_caption():
    runs = query("select finished_at, status from analytics.etl_runs where status = 'success' "
                 "order by finished_at desc limit 1")
    if runs.empty:
        st.caption("The pipeline has not finished a run yet.")
        return
    age = pd.Timestamp.now(tz="UTC") - pd.to_datetime(runs["finished_at"].iloc[0], utc=True)
    mins = int(age.total_seconds() // 60)
    st.caption(f"Charts use pipeline data from {mins} min ago" if mins else "Charts use pipeline data from just now")


def table_view(df: pd.DataFrame, label: str = "Show as table"):
    with st.expander(label):
        st.dataframe(df, hide_index=True, width="stretch")
