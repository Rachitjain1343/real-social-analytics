import altair as alt
import pandas as pd
import streamlit as st

from common import INK, ORDINAL_BLUE, SEQ_BLUE, freshness_caption, query, table_view

st.title("Retention & funnel")
freshness_caption()

# ---------- Activation funnel: horizontal bars, ordinal blue (darker = further along)
funnel = query("select step, label, users from analytics.activation_funnel order by step")
if funnel.empty or funnel["users"].iloc[0] == 0:
    st.info("No users yet.")
    st.stop()
funnel["of_signups"] = funnel["users"] / funnel["users"].iloc[0]
order = funnel["label"].tolist()
st.altair_chart(
    alt.Chart(funnel, title="From sign-up to habit (all time)").mark_bar(size=22).encode(
        y=alt.Y("label:N", sort=order, title=None),
        x=alt.X("users:Q", title=None),
        color=alt.Color("label:N", sort=order, scale=alt.Scale(domain=order, range=ORDINAL_BLUE), legend=None),
        tooltip=[alt.Tooltip("label:N", title="Step"), alt.Tooltip("users:Q", title="Users"),
                 alt.Tooltip("of_signups:Q", title="Of sign-ups", format=".0%")],
    ) + alt.Chart(funnel).mark_text(align="left", dx=6, color=INK).encode(
        y=alt.Y("label:N", sort=order), x="users:Q",
        text=alt.Text("of_signups:Q", format=".0%")),
    width="stretch")

# ---------- Weekly retention: cohort grid, single-hue ramp
st.subheader("Weekly retention")
st.caption("Each row is the people who joined that week. Each cell is the share of them active "
           "(posted, reacted, asked or followed) N weeks later.")
ret = query("select cohort_week, week_n, cohort_size, retained from analytics.weekly_retention")
if ret.empty:
    st.info("Not enough data yet.")
    st.stop()
ret["rate"] = ret["retained"] / ret["cohort_size"]
ret["cohort"] = pd.to_datetime(ret["cohort_week"]).dt.strftime("%d %b") + " (" + ret["cohort_size"].astype(str) + ")"
cohorts = ret.sort_values("cohort_week")["cohort"].unique().tolist()
base = alt.Chart(ret).encode(
    x=alt.X("week_n:O", title="Weeks after joining"),
    y=alt.Y("cohort:N", sort=cohorts, title="Joined week of (people)"),
)
cells = base.mark_rect(stroke="white", strokeWidth=2).encode(
    color=alt.Color("rate:Q", title="Active", scale=alt.Scale(domain=[0, 1], range=SEQ_BLUE), legend=alt.Legend(format=".0%")),
    tooltip=[alt.Tooltip("cohort:N", title="Cohort"), alt.Tooltip("week_n:O", title="Week"),
             alt.Tooltip("retained:Q", title="Active"), alt.Tooltip("rate:Q", title="Share", format=".0%")],
)
labels = base.mark_text(fontSize=11).encode(
    text=alt.Text("rate:Q", format=".0%"),
    color=alt.condition("datum.rate > 0.55", alt.value("white"), alt.value(INK)),
)
st.altair_chart((cells + labels).properties(height=max(120, 32 * len(cohorts))), width="stretch")

table_view(ret[["cohort_week", "week_n", "cohort_size", "retained", "rate"]].sort_values(["cohort_week", "week_n"]))
