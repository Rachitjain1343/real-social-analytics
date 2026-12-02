"""Forecast: next week's active users and posts (scikit-learn linear regression, fitted by the pipeline)."""
import altair as alt
import pandas as pd
import streamlit as st

from common import INK, INK_2, SINGLE, freshness_caption, query, table_view

MIN_WEEKS = 4  # keep in step with pipeline/forecast.py
NAMES = {"active_users": "Active users", "posts": "Posts"}

st.title("Forecast")
st.caption("Next week's active users and posts, from a linear trend fitted with scikit-learn "
           "on recent complete weeks. Weeks run Monday to Sunday, India time.")
freshness_caption()

weekly = query("select week, active_users, posts, complete from analytics.weekly_kpis order by week")
fc = query("select * from analytics.weekly_forecast order by metric, horizon")
weekly["week"] = pd.to_datetime(weekly["week"])
done = weekly[weekly["complete"]]

if fc.empty:
    need = MIN_WEEKS - len(done)
    st.info(f"The forecast starts once there are {MIN_WEEKS} complete weeks of activity. "
            f"There {'is' if len(done) == 1 else 'are'} {len(done)} so far, so it needs "
            f"{need} more week{'s' if need != 1 else ''}. Until then, here is the weekly history.")
    if not weekly.empty:
        table_view(weekly.assign(week=weekly["week"].dt.date), "Weekly history")
    st.stop()

fc["target_week"] = pd.to_datetime(fc["target_week"])
nxt = fc[fc["horizon"] == 2].set_index("metric")
cur = fc[fc["horizon"] == 1].set_index("metric")
last = done.iloc[-1]
span = lambda d: f"{d:%d %b} – {(d + pd.Timedelta(days=6)):%d %b}"

# ---------- Headline: next week
target = nxt["target_week"].iloc[0]
st.subheader(f"Next week · {span(target)}")
c = st.columns(2)
for col, m in zip(c, ["active_users", "posts"]):
    r = nxt.loc[m]
    col.metric(f"{NAMES[m]} (forecast)", f"{r['predicted']:.0f}",
               f"{r['predicted'] - last[m]:+.0f} vs last week", delta_color="off")
    col.caption(f"80% range: {r['lower']:.0f} to {r['upper']:.0f} · trend {r['slope']:+.1f} per week")


# ---------- One chart per metric (different scales: never one chart with two y-axes)
def metric_chart(m: str) -> alt.LayerChart:
    hist = done[["week", m]].rename(columns={m: "value"})
    now_row = weekly[~weekly["complete"]][["week", m]].rename(columns={m: "value"})
    f = fc[fc["metric"] == m].rename(columns={"target_week": "week"})
    # forecast path starts at the last real week so the dashed line joins the solid one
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
    return alt.layer(*layers, title=NAMES[m]).properties(height=260)


left, right = st.columns(2)
left.altair_chart(metric_chart("active_users"), width="stretch")
right.altair_chart(metric_chart("posts"), width="stretch")
st.caption("Solid line: real weeks. Dashed line and shaded band: forecast with its 80% range. "
           "Grey tick: the current week so far (not finished, so not used to fit).")

# ---------- How good is it?
st.subheader("How well the model has done")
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

table_view(pd.concat([
    done.assign(kind="actual")[["week", "kind", "active_users", "posts"]],
    fc.pivot_table(index="target_week", columns="metric", values="predicted").reset_index()
      .rename(columns={"target_week": "week"}).assign(kind="forecast"),
], ignore_index=True).assign(week=lambda d: pd.to_datetime(d["week"]).dt.date), "Show as table")
