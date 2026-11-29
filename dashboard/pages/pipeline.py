import pandas as pd
import streamlit as st

from common import query

st.title("Pipeline health")
runs = query("select id, started_at, finished_at, status, rows_extracted, rows_deleted, checks_failed, error "
             "from analytics.etl_runs order by id desc limit 50")
if runs.empty:
    st.info("No pipeline runs yet.")
    st.stop()

for col in ("started_at", "finished_at"):
    runs[col] = pd.to_datetime(runs[col], utc=True).dt.tz_convert("Asia/Kolkata")
runs["seconds"] = (runs["finished_at"] - runs["started_at"]).dt.total_seconds().round(1)
ok = runs[runs["status"] == "success"]
last = runs.iloc[0]

c = st.columns(4)
if not ok.empty:
    age = (pd.Timestamp.now(tz="Asia/Kolkata") - ok["finished_at"].iloc[0]).total_seconds() / 60
    c[0].metric("Data age", f"{age:.0f} min")
c[1].metric("Last run", "✅ success" if last["status"] == "success" else f"❌ {last['status']}")
c[2].metric("Success rate (last 50)", f"{(runs['status'] == 'success').mean():.0%}")
c[3].metric("Median run time", f"{runs['seconds'].median():.1f} s")

failed = runs[runs["status"] == "failed"]
if not failed.empty:
    st.warning(f"{len(failed)} of the last {len(runs)} runs failed. Latest problem: "
               f"{failed.iloc[0]['checks_failed'] or failed.iloc[0]['error']}")

st.dataframe(runs[["id", "started_at", "status", "seconds", "rows_extracted", "rows_deleted", "checks_failed", "error"]],
             hide_index=True, width="stretch")
