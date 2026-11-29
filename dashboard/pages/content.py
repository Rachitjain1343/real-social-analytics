import altair as alt
import pandas as pd
import streamlit as st

from common import (DOMAIN_COLORS, DOMAIN_NAMES, DOMAINS, SEQ_BLUE, date_range, freshness_caption,
                    kpis, query, table_view)

st.title("Content")
start, end, days = date_range()
freshness_caption()
df = kpis(start, end)
if df.empty:
    st.info("No data in this range yet.")
    st.stop()

# ---------- Posts per day by area: stacked bars, fixed area order and colours
long = df[["day"] + [f"posts_{d}" for d in DOMAINS]].melt(id_vars="day", var_name="area", value_name="posts")
long["area"] = long["area"].str.replace("posts_", "").map(DOMAIN_NAMES)
order = [DOMAIN_NAMES[d] for d in DOMAINS]
color = alt.Color("area:N", title=None, sort=order,
                  scale=alt.Scale(domain=order, range=[DOMAIN_COLORS[d] for d in DOMAINS]))
bar_size = min(24, max(4, 600 // max(len(df), 1)))
stack = alt.Chart(long, title="Posts per day, by area").mark_bar(size=bar_size, stroke="white", strokeWidth=2).encode(
    x=alt.X("day:T", title=None),
    y=alt.Y("posts:Q", title=None, stack="zero"),
    color=color,
    order=alt.Order("area_order:Q"),
    tooltip=[alt.Tooltip("day:T", title="Day"), alt.Tooltip("area:N", title="Area"), alt.Tooltip("posts:Q", title="Posts")],
).transform_calculate(area_order=f"indexof({order}, datum.area)")
st.altair_chart(stack, width="stretch")

left, right = st.columns(2)

# ---------- Share of posts by area over the range
with left:
    share = pd.DataFrame({"area": order, "posts": [int(df[f"posts_{d}"].sum()) for d in DOMAINS]})
    total = share["posts"].sum()
    share["share"] = share["posts"] / total if total else 0
    st.altair_chart(
        alt.Chart(share, title="Share of posts by area").mark_bar(size=22).encode(
            y=alt.Y("area:N", sort=order, title=None),
            x=alt.X("posts:Q", title=None),
            color=alt.Color("area:N", scale=alt.Scale(domain=order, range=[DOMAIN_COLORS[d] for d in DOMAINS]), legend=None),
            tooltip=[alt.Tooltip("area:N", title="Area"), alt.Tooltip("posts:Q", title="Posts"),
                     alt.Tooltip("share:Q", title="Share", format=".0%")],
        ) + alt.Chart(share).mark_text(align="left", dx=6, color="#191919").encode(
            y=alt.Y("area:N", sort=order), x="posts:Q", text=alt.Text("share:Q", format=".0%")),
        width="stretch")

# ---------- When people post: weekday x hour heatmap (all time), single-hue ramp
with right:
    heat = query("select weekday, hour, posts from analytics.activity_heatmap")
    days_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    heat["weekday_name"] = heat["weekday"].map(dict(enumerate(days_names)))
    st.altair_chart(
        alt.Chart(heat, title="When posts are made (all time, India time)").mark_rect(stroke="white", strokeWidth=1).encode(
            x=alt.X("hour:O", title="Hour of day"),
            y=alt.Y("weekday_name:N", sort=days_names, title=None),
            color=alt.Color("posts:Q", title="Posts", scale=alt.Scale(range=SEQ_BLUE)),
            tooltip=[alt.Tooltip("weekday_name:N", title="Day"), alt.Tooltip("hour:O", title="Hour"),
                     alt.Tooltip("posts:Q", title="Posts")],
        ), width="stretch")

table_view(df[["day"] + [f"posts_{d}" for d in DOMAINS] + ["posts"]].assign(day=df["day"].dt.date))
