import altair as alt
import pandas as pd
import streamlit as st

from common import INK, SINGLE, date_range, freshness_caption, kpis, live_now, query, table_view

st.title("Overview")


@st.fragment(run_every=30)
def right_now():
    """Straight from the app (no pipeline delay), refreshed every 30 seconds."""
    live = live_now()
    c = st.columns(4)
    c[0].metric("Posts in the last hour", int(live["posts_last_hour"]))
    c[1].metric("Posts today", int(live["posts_today"]))
    c[2].metric("Sign-ups today", int(live["signups_today"]))
    c[3].metric("Users", int(live["total_users"]))
    st.caption(f"Live · checked {pd.Timestamp(live['checked_at']).tz_convert('Asia/Kolkata'):%H:%M:%S} India time")


st.subheader("Right now")
right_now()

st.divider()
start, end, days = date_range()
freshness_caption()
df = kpis(start, end)
if df.empty:
    st.info("No data in this range yet.")
    st.stop()

# Change vs the previous period of the same length
prev = pd.DataFrame()
if days:
    prev = kpis(start - pd.Timedelta(days=days), start - pd.Timedelta(days=1))


def delta(col):
    if prev.empty:
        return None
    return int(df[col].sum() - prev[col].sum())


c = st.columns(4)
c[0].metric("New users", int(df["new_users"].sum()), delta("new_users"))
c[1].metric("Posts", int(df["posts"].sum()), delta("posts"))
c[2].metric("Reactions", int(df["reactions"].sum()), delta("reactions"))
c[3].metric("Avg. active users / day", f"{df['active_users'].mean():.1f}",
            None if prev.empty else f"{df['active_users'].mean() - prev['active_users'].mean():+.1f}")

# Total users over time: snapshots where we have them, otherwise the running sum of sign-ups
all_kpis = query("select day, new_users from analytics.daily_kpis order by day")
all_kpis["day"] = pd.to_datetime(all_kpis["day"])
all_kpis["total_users"] = all_kpis["new_users"].cumsum()
growth = all_kpis[(all_kpis["day"] >= pd.Timestamp(start)) & (all_kpis["day"] <= pd.Timestamp(end))]

left, right = st.columns(2)
with left:
    line = alt.Chart(growth, title="Total users").mark_line(color=SINGLE).encode(
        x=alt.X("day:T", title=None),
        y=alt.Y("total_users:Q", title=None),
        tooltip=[alt.Tooltip("day:T", title="Day"), alt.Tooltip("total_users:Q", title="Users")],
    )
    end_dot = alt.Chart(growth.tail(1)).mark_point(filled=True, size=70, color=SINGLE, stroke="white", strokeWidth=2).encode(
        x="day:T", y="total_users:Q")
    end_label = alt.Chart(growth.tail(1)).mark_text(align="left", dx=8, color=INK, fontWeight=600).encode(
        x="day:T", y="total_users:Q", text="total_users:Q")
    st.altair_chart(line + end_dot + end_label, width="stretch")
with right:
    bars = alt.Chart(df, title="Active users per day").mark_bar(color=SINGLE, size=min(24, max(4, 600 // max(len(df), 1)))).encode(
        x=alt.X("day:T", title=None),
        y=alt.Y("active_users:Q", title=None),
        tooltip=[alt.Tooltip("day:T", title="Day"), alt.Tooltip("active_users:Q", title="Active users"),
                 alt.Tooltip("posters:Q", title="Of whom posted")],
    )
    st.altair_chart(bars, width="stretch")

table_view(df[["day", "new_users", "new_users_google", "active_users", "posters", "posts", "reactions",
               "questions", "answers", "follows"]].assign(day=df["day"].dt.date))
