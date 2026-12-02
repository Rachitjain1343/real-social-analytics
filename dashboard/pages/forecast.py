"""Forecast: next week's active users and posts (scikit-learn linear regression, fitted by the pipeline).

Until there is enough real history, the page shows "See how it works": the same
model code run on a clearly labelled sample history, so the method is visible.
"""
import sys
from datetime import timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from common import INK, INK_2, SINGLE, freshness_caption, query, table_view

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root, for pipeline.forecast
from pipeline.forecast import MIN_WEEKS, forecast  # noqa: E402

NAMES = {"active_users": "Active users", "posts": "Posts"}


def span(d) -> str:
    return f"{d:%d %b} – {(d + pd.Timedelta(days=6)):%d %b}"


def metric_chart(m: str, weekly: pd.DataFrame, fc: pd.DataFrame, title: str) -> alt.LayerChart:
    done = weekly[weekly["complete"]]
    last = done.iloc[-1]
    hist = done[["week", m]].rename(columns={m: "value"})
    now_row = weekly[~weekly["complete"]][["week", m]].rename(columns={m: "value"})
    f = fc[fc["metric"] == m].rename(columns={"target_week": "week"})
    # the forecast path starts at the last real week so the dashed line joins the solid one
    path = pd.concat([pd.DataFrame({"week": [last["week"]], "predicted": [float(last[m])],
                                    "lower": [float(last[m])], "upper": [float(last[m])]}),
                      f[["week", "predicted", "lower", "upper"]]], ignore_index=True)
    x = alt.X("week:T", title=None, axis=alt.Axis(format="%d %b", tickCount="week"))
    band = alt.Chart(path).mark_area(color=SINGLE, opacity=0.1).encode(x=x, y="lower:Q", y2="upper:Q")
    actual = alt.Chart(hist).mark_line(color=SINGLE).encode(x=x, y=alt.Y("value:Q", title=None))
    actual_pts = alt.Chart(hist).mark_point(filled=True, size=64, color=SINGLE, stroke="white", strokeWidth=2).encode(
        x=x, y="value:Q",
        tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y"), alt.Tooltip("value:Q", title=NAMES[m])])
    proj = alt.Chart(path).mark_line(color=SINGLE, strokeDash=[5, 4]).encode(x=x, y="predicted:Q")
    proj_pts = alt.Chart(f).mark_point(size=64, color=SINGLE, strokeWidth=2, fill="white").encode(
        x=x, y="predicted:Q",
        tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %b %Y"),
                 alt.Tooltip("predicted:Q", title="Forecast", format=".0f"),
                 alt.Tooltip("lower:Q", title="80% low", format=".0f"),
                 alt.Tooltip("upper:Q", title="80% high", format=".0f")])
    label = alt.Chart(f[f["horizon"] == 2]).mark_text(align="left", dx=10, color=INK, fontWeight=600).encode(
        x=x, y="predicted:Q", text=alt.Text("predicted:Q", format=".0f"))
    layers = [band, actual, actual_pts, proj, proj_pts, label]
    if not now_row.empty:  # this week so far: a small grey tick, clearly not a full week
        layers.append(alt.Chart(now_row).mark_tick(color=INK_2, thickness=2, size=14).encode(
            x=x, y="value:Q",
            tooltip=[alt.Tooltip("week:T", title="This week so far, from", format="%d %b"),
                     alt.Tooltip("value:Q", title=NAMES[m])]))
    return alt.layer(*layers, title=title).properties(height=260)


def render(weekly: pd.DataFrame, fc: pd.DataFrame, sample: bool = False) -> None:
    """Headline numbers, one chart per metric, and the backtest. Same view for real and sample data."""
    prefix = "Sample · " if sample else ""
    fc = fc.copy()
    fc["target_week"] = pd.to_datetime(fc["target_week"])
    nxt = fc[fc["horizon"] == 2].set_index("metric")
    cur = fc[fc["horizon"] == 1].set_index("metric")
    last = weekly[weekly["complete"]].iloc[-1]

    st.subheader(f"{prefix}Next week · {span(nxt['target_week'].iloc[0])}")
    c = st.columns(2)
    for col, m in zip(c, ["active_users", "posts"]):
        r = nxt.loc[m]
        col.metric(f"{NAMES[m]} (forecast)", f"{r['predicted']:.0f}",
                   f"{r['predicted'] - last[m]:+.0f} vs last week", delta_color="off")
        col.caption(f"80% range: {r['lower']:.0f} to {r['upper']:.0f} · trend {r['slope']:+.1f} per week")

    # one chart per metric: different scales, never one chart with two y-axes
    left, right = st.columns(2)
    left.altair_chart(metric_chart("active_users", weekly, fc, prefix + NAMES["active_users"]), width="stretch")
    right.altair_chart(metric_chart("posts", weekly, fc, prefix + NAMES["posts"]), width="stretch")
    st.caption("Solid line: real weeks. Dashed line and shaded band: forecast with its 80% range. "
               "Grey tick: the current week so far (not finished, so not used to fit).")

    st.subheader(f"{prefix}How well the model has done")
    rows = []
    for m in ["active_users", "posts"]:
        r = nxt.loc[m]
        if pd.isna(r["mae"]):
            verdict = "Not enough weeks to backtest yet"
        elif r["mae"] < r["naive_mae"]:
            verdict = "Better than the naive guess"
        elif r["mae"] == r["naive_mae"]:
            verdict = "Same as the naive guess"
        else:
            verdict = "Worse than the naive guess"
        rows.append({"Metric": NAMES[m], "Weeks fitted": int(r["weeks_used"]),
                     "Model error (avg, 1 week ahead)": None if pd.isna(r["mae"]) else round(r["mae"], 1),
                     "Naive error (same as last week)": None if pd.isna(r["naive_mae"]) else round(r["naive_mae"], 1),
                     "Verdict": verdict})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Backtest: for each of the last few weeks, the model is refitted on the weeks before it and asked "
               "to predict it. Its average miss is compared with simply repeating the previous week. "
               f"This week ({span(cur['target_week'].iloc[0])}) is forecast at "
               f"{cur.loc['active_users', 'predicted']:.0f} active users and {cur.loc['posts', 'predicted']:.0f} posts.")

    done = weekly[weekly["complete"]]
    table_view(pd.concat([
        done.assign(kind="actual")[["week", "kind", "active_users", "posts"]],
        fc.pivot_table(index="target_week", columns="metric", values="predicted").reset_index()
          .rename(columns={"target_week": "week"}).assign(kind="forecast"),
    ], ignore_index=True).assign(week=lambda d: pd.to_datetime(d["week"]).dt.date),
        "Sample data as a table" if sample else "Show as table")


def sample_history(today) -> pd.DataFrame:
    """Eight made-up complete weeks with a noisy upward trend, plus a part-filled current week.
    Dated relative to today so the example always looks current. Not Real Social data."""
    monday = today - timedelta(days=today.weekday())
    active = [4, 9, 8, 13, 12, 17, 16, 21]
    posts = [3, 6, 10, 9, 15, 14, 19, 22]
    n = len(active)
    df = pd.DataFrame({"week": [monday - timedelta(weeks=n - i) for i in range(n)],
                       "active_users": active, "posts": posts, "complete": True})
    df = pd.concat([df, pd.DataFrame([{"week": monday, "active_users": 7, "posts": 5, "complete": False}])],
                   ignore_index=True)
    df["week"] = pd.to_datetime(df["week"])
    return df


# ---------------------------------------------------------------- page
st.title("Forecast")
st.caption("Next week's active users and posts, from a linear trend fitted with scikit-learn "
           "on recent complete weeks. Weeks run Monday to Sunday, India time.")
freshness_caption()

weekly = query("select week, active_users, posts, complete from analytics.weekly_kpis order by week")
fc = query("select * from analytics.weekly_forecast order by metric, horizon")
weekly["week"] = pd.to_datetime(weekly["week"])

if not fc.empty:
    render(weekly, fc)
    st.stop()

done = weekly[weekly["complete"]]
need = MIN_WEEKS - len(done)
st.info(f"The real forecast starts once there are {MIN_WEEKS} complete weeks of activity. "
        f"There {'is' if len(done) == 1 else 'are'} {len(done)} so far, so it needs "
        f"{need} more week{'s' if need != 1 else ''}. Until then, the weekly history is below, "
        "and **See how it works** runs the same model on sample data.")
if not weekly.empty:
    table_view(weekly.assign(week=weekly["week"].dt.date), "Real weekly history")

st.divider()
st.header("See how it works")
st.warning("**Sample data, not Real Social's.** Eight made-up weeks with a noisy upward trend, run through "
           "the exact model the pipeline uses (`pipeline/forecast.py`). This section disappears once the "
           "real forecast is ready.", icon=":material/science:")
today = pd.Timestamp.now(tz="Asia/Kolkata").date()
demo = sample_history(today)
render(demo, forecast(demo.assign(week=demo["week"].dt.date), today), sample=True)
