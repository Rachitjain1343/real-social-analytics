import altair as alt
import streamlit as st

from common import SINGLE, date_range, freshness_caption, kpis, query, table_view

st.title("Engagement")
start, end, days = date_range()
freshness_caption()
df = kpis(start, end)
if df.empty:
    st.info("No data in this range yet.")
    st.stop()

totals = dict(query("select metric, value from analytics.totals").values)
c = st.columns(4)
c[0].metric("Reactions", int(df["reactions"].sum()))
c[1].metric("Questions asked", int(df["questions"].sum()))
answered = totals.get("answered_questions", 0)
asked = totals.get("total_questions", 0)
c[2].metric("Questions answered (all time)", f"{answered / asked:.0%}" if asked else "–")
c[3].metric("New follows", int(df["follows"].sum()))

# Small multiples: each measure on its own axis, one hue (no colour legend needed)
metrics = [("reactions", "Reactions per day"), ("questions", "Questions per day"),
           ("answers", "Answers per day"), ("follows", "Follows per day")]
size = min(24, max(4, 520 // max(len(df), 1)))
cols = st.columns(2)
for i, (col, title) in enumerate(metrics):
    with cols[i % 2]:
        st.altair_chart(alt.Chart(df, title=title).mark_bar(color=SINGLE, size=size).encode(
            x=alt.X("day:T", title=None),
            y=alt.Y(f"{col}:Q", title=None, axis=alt.Axis(tickMinStep=1)),
            tooltip=[alt.Tooltip("day:T", title="Day"), alt.Tooltip(f"{col}:Q", title=title.split(" per")[0])],
        ).properties(height=200), width="stretch")

table_view(df[["day", "reactions", "questions", "answers", "follows", "reports"]].assign(day=df["day"].dt.date))
