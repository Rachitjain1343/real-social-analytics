"""Real Social analytics dashboard.  Run locally:  streamlit run dashboard/app.py"""
import streamlit as st

st.set_page_config(page_title="Real Social analytics", page_icon="📈", layout="wide")

pages = [
    st.Page("pages/overview.py", title="Overview", icon="📊", default=True),
    st.Page("pages/content.py", title="Content", icon="🧩"),
    st.Page("pages/engagement.py", title="Engagement", icon="💬"),
    st.Page("pages/retention.py", title="Retention & funnel", icon="🔁"),
    st.Page("pages/forecast.py", title="Forecast", icon="🔮"),
    st.Page("pages/pipeline.py", title="Pipeline health", icon="🛠️"),
]
st.navigation(pages).run()
