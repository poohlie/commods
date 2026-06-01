"""BCOM Commodities Commentary Tool — entry point."""
import streamlit as st

st.set_page_config(page_title="BCOM Commodities Commentary", layout="wide")

pg = st.navigation([
    st.Page("pages/workflow.py",  title="Workflow",              icon="📝", default=True),
    st.Page("pages/history.py",   title="Commentary History",    icon="📋"),
])
pg.run()
