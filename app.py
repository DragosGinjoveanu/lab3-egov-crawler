import pandas as pd
import streamlit as st

from crawler import run_all_crawlers
from database import get_last_crawl_time, load_all_plans

st.set_page_config(
    page_title="Public Procurement Plans Aggregator",
    page_icon="🏛️",
    layout="wide",
)

if "df_plans" not in st.session_state:
    st.session_state["df_plans"] = load_all_plans()

header_col1, header_col2 = st.columns([3, 1])

with header_col1:
    st.title("Public Procurement Plans Aggregator (PAP / PAAP)")
    st.caption(
        "Data collected directly from official Romanian ministry websites (excluding SEAP/SICAP)"
    )

with header_col2:
    st.write("")
    if st.button("🔄 Refresh data (Crawler)", type="primary", use_container_width=True):
        progress_bar = st.progress(0.0)
        status_box = st.empty()

        def update_progress(msg: str, current: int, total: int) -> None:
            status_box.info(msg)
            if total > 0:
                progress_bar.progress(min(current / total, 1.0))

        run_all_crawlers(save_to_db=True, progress_callback=update_progress, verbose=False)
        st.session_state["df_plans"] = load_all_plans()
        status_box.empty()
        progress_bar.empty()
        st.rerun()

last_update = get_last_crawl_time()
if last_update:
    st.caption(f"Last database update: **{last_update}**")

df: pd.DataFrame = st.session_state["df_plans"]

if df.empty:
    st.warning("No documents found in the database. Click the refresh button to start the crawler.")
    st.stop()

available_ministries = ["All ministries"] + sorted(df["ministry"].dropna().unique().tolist())

unique_years = df["year"].dropna().astype(str).unique().tolist()
numeric_years = sorted([y for y in unique_years if y != "Unknown"], reverse=True)
available_years = ["All years"] + numeric_years + (["Unknown"] if "Unknown" in unique_years else [])

st.subheader("Filter results")
filter_col1, filter_col2 = st.columns(2)

with filter_col1:
    selected_ministry = st.selectbox("Ministry", available_ministries, index=0)

with filter_col2:
    selected_year = st.selectbox("Plan year", available_years, index=0)

df_filtered = df.copy()

if selected_ministry != "All ministries":
    df_filtered = df_filtered[df_filtered["ministry"] == selected_ministry]

if selected_year != "All years":
    df_filtered = df_filtered[df_filtered["year"].astype(str) == selected_year]

st.divider()

stat_col1, stat_col2, stat_col3 = st.columns(3)
stat_col1.metric("Total documents collected", len(df))
stat_col2.metric("Displayed documents (filtered)", len(df_filtered))
stat_col3.metric("Indexed ministries", df["ministry"].nunique())

df_display = df_filtered[["ministry", "title", "year", "document_url", "source_page"]].rename(
    columns={
        "ministry": "Ministry",
        "title": "Document title",
        "year": "Plan year",
        "document_url": "Direct document link",
        "source_page": "Official source page",
    }
)

csv_bytes = df_display.to_csv(index=False).encode("utf-8-sig")

table_header_col1, table_header_col2 = st.columns([3, 1])
with table_header_col1:
    st.subheader(f"Results ({len(df_display)} documents)")
with table_header_col2:
    st.download_button(
        label=f"📥 Export CSV selection ({len(df_display)})",
        data=csv_bytes,
        file_name="filtered_procurement_plans.csv",
        mime="text/csv",
        use_container_width=True,
        disabled=df_display.empty,
    )

st.dataframe(
    df_display,
    use_container_width=True,
    hide_index=True,
    column_config={
        "Ministry": st.column_config.TextColumn("Ministry", width="medium"),
        "Document title": st.column_config.TextColumn("Document title", width="large"),
        "Plan year": st.column_config.TextColumn("Plan year", width="small"),
        "Direct document link": st.column_config.LinkColumn("Direct document link"),
        "Official source page": st.column_config.LinkColumn("Official source page"),
    },
)