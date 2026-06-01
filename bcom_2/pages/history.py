"""Commentary History — view all past and in-progress commentary records."""
import sys
from pathlib import Path

# Make project root importable when run as a page
sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import streamlit as st

from modules import logger

st.title("📋 Commentary History")

STATUS_COLOUR = {
    "approved":          "🟢",
    "pending_review":    "🟡",
    "revision_requested":"🔴",
}

records = logger.get_all()

if not records:
    st.info("No commentary records found yet.")
    st.stop()

# ── Summary table ─────────────────────────────────────────────────────────────
summary_rows = []
for r in reversed(records):  # newest first
    summary_rows.append({
        "Status":    f"{STATUS_COLOUR.get(r.get('status',''), '⚪')} {r.get('status','').replace('_',' ').title()}",
        "ID":        r.get("commentary_id", ""),
        "Period":    f"{r.get('quarter','')} {r.get('fy_label','')}",
        "QTD":       f"{r.get('period_qtd_start','')} → {r.get('period_qtd_end','')}",
        "FYTD end":  r.get("period_fytd_end", ""),
        "Preparer":  r.get("preparer", ""),
        "Reviewer":  r.get("reviewer", "") or "—",
        "Version":   r.get("version", 1),
        "Timestamp": r.get("timestamp", "")[:19].replace("T", " "),
    })

summary_df = pd.DataFrame(summary_rows)
st.dataframe(summary_df, use_container_width=True, hide_index=True)

st.divider()

# ── Detail viewer ─────────────────────────────────────────────────────────────
st.subheader("Record Detail")

ids = [r.get("commentary_id", "") for r in reversed(records)]
selected_id = st.selectbox("Select record to inspect", options=ids)

record = next((r for r in records if r.get("commentary_id") == selected_id), None)

if record:
    col_meta, col_status = st.columns([3, 1])
    with col_meta:
        st.markdown(
            f"**{record.get('fy_label','')} {record.get('quarter','')}** "
            f"— v{record.get('version',1)} · Preparer: **{record.get('preparer','')}** "
            f"· Reviewer: **{record.get('reviewer','') or 'not yet reviewed'}**"
        )
        st.caption(
            f"QTD: {record.get('period_qtd_start','')} → {record.get('period_qtd_end','')} | "
            f"FYTD: {record.get('period_fytd_start','')} → {record.get('period_fytd_end','')} | "
            f"Logged: {record.get('timestamp','')[:19].replace('T',' ')} UTC"
        )
    with col_status:
        status = record.get("status", "")
        st.markdown(
            f"**Status:** {STATUS_COLOUR.get(status,'⚪')} {status.replace('_',' ').title()}"
        )

    tab_approved, tab_submitted, tab_reviewer = st.tabs(
        ["✅ Final / Approved", "📤 Preparer Submission", "🖊 Reviewer Version"]
    )

    with tab_approved:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**QTD**")
            st.text_area(
                "", value=record.get("qtd_commentary", ""),
                height=200, disabled=True, key="hist_qtd_final"
            )
        with c2:
            st.markdown("**FYTD**")
            st.text_area(
                "", value=record.get("fytd_commentary", ""),
                height=200, disabled=True, key="hist_fytd_final"
            )

    with tab_submitted:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**QTD (submitted)**")
            st.text_area(
                "", value=record.get("qtd_commentary_submitted", ""),
                height=200, disabled=True, key="hist_qtd_sub"
            )
        with c2:
            st.markdown("**FYTD (submitted)**")
            st.text_area(
                "", value=record.get("fytd_commentary_submitted", ""),
                height=200, disabled=True, key="hist_fytd_sub"
            )

    with tab_reviewer:
        rev_qtd  = record.get("qtd_commentary_reviewer_version", "")
        rev_fytd = record.get("fytd_commentary_reviewer_version", "")
        if rev_qtd or rev_fytd:
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**QTD (reviewer version)**")
                st.text_area("", value=rev_qtd, height=200, disabled=True, key="hist_qtd_rev")
            with c2:
                st.markdown("**FYTD (reviewer version)**")
                st.text_area("", value=rev_fytd, height=200, disabled=True, key="hist_fytd_rev")
        else:
            st.info("No reviewer edits recorded for this entry.")

    # ── Download approved commentary ──────────────────────────────────────────
    if record.get("status") == "approved":
        st.divider()
        period_label = f"{record.get('quarter','')} {record.get('fy_label','')}"
        col_dl1, col_dl2, _ = st.columns([1, 1, 3])
        with col_dl1:
            st.download_button(
                "⬇ Download .txt",
                data=(
                    f"BCOM Commodities Commentary — {period_label}\n\n"
                    f"QTD\n{record.get('qtd_commentary','')}\n\n"
                    f"FYTD\n{record.get('fytd_commentary','')}\n"
                ).encode(),
                file_name=f"bcom_commentary_{selected_id}.txt",
                mime="text/plain",
            )
        with col_dl2:
            try:
                import io
                from docx import Document
                doc = Document()
                doc.add_heading(f"BCOM Commodities Commentary — {period_label}", level=1)
                doc.add_heading("QTD", level=2)
                doc.add_paragraph(record.get("qtd_commentary", ""))
                doc.add_heading("FYTD", level=2)
                doc.add_paragraph(record.get("fytd_commentary", ""))
                buf = io.BytesIO()
                doc.save(buf)
                st.download_button(
                    "⬇ Download .docx",
                    data=buf.getvalue(),
                    file_name=f"bcom_commentary_{selected_id}.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            except Exception:
                pass
