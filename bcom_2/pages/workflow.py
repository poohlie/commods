"""BCOM Commodities Commentary — Workflow (Preparer & Reviewer)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import difflib
import io
from datetime import date

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

import config
from modules import data_loader, summarizer, drafter, enricher, logger

COMP_COLOURS = {
    "ENERGY":            "#2196F3",
    "INDUSTRIAL METALS": "#FF9800",
    "AGRICULTURE":       "#4CAF50",
    "PRECIOUS METALS":   "#9C27B0",
    "LIVESTOCK":         "#F44336",
}

# ── Sidebar ───────────────────────────────────────────────────────────────────
st.sidebar.title("BCOM Commentary Tool")
role = st.sidebar.radio("I am the:", ["Preparer", "Reviewer"])
st.session_state["role"] = role

if role == "Preparer":
    preparer_name = st.sidebar.text_input("Your name", value=st.session_state.get("preparer_name", ""))
    st.session_state["preparer_name"] = preparer_name
else:
    reviewer_name = st.sidebar.text_input("Your name", value=st.session_state.get("reviewer_name", ""))
    st.session_state["reviewer_name"] = reviewer_name

if not config.ANTHROPIC_API_KEY:
    st.sidebar.warning("ANTHROPIC_API_KEY not set in environment.")

# ── Helpers ───────────────────────────────────────────────────────────────────

def derive_periods(reporting_date: date):
    m, y = reporting_date.month, reporting_date.year
    fy_start_year = y if m >= 4 else y - 1
    fy_label = f"FY{str(fy_start_year)[2:]}/{str(fy_start_year+1)[2:]}"
    fytd_start = date(fy_start_year, 4, 1)
    fytd_end = reporting_date
    if 4 <= m <= 6:
        quarter, qtd_start = "Q1", date(y, 4, 1)
    elif 7 <= m <= 9:
        quarter, qtd_start = "Q2", date(y, 7, 1)
    elif 10 <= m <= 12:
        quarter, qtd_start = "Q3", date(y, 10, 1)
    else:
        quarter, qtd_start = "Q4", date(y, 1, 1)
    return qtd_start, reporting_date, fytd_start, fytd_end, fy_label, quarter


def fmt_pct(v: float, decimals: int = 3) -> str:
    return f"{v * 100:.{decimals}f}%"


def render_diff(left_text: str, right_text: str, left_label="Submitted", right_label="Reviewer edits"):
    differ = difflib.HtmlDiff(wrapcolumn=80)
    html = differ.make_file(
        left_text.splitlines(keepends=True),
        right_text.splitlines(keepends=True),
        fromdesc=left_label,
        todesc=right_label,
    )
    components.html(html, height=350, scrolling=True)


def download_txt(qtd: str, fytd: str, period_label: str, fy_label: str) -> bytes:
    return f"BCOM Commodities Commentary — {period_label} ({fy_label})\n\nQTD\n{qtd}\n\nFYTD\n{fytd}\n".encode()


def download_docx(qtd: str, fytd: str, period_label: str, fy_label: str) -> bytes:
    from docx import Document
    doc = Document()
    doc.add_heading(f"BCOM Commodities Commentary — {period_label} ({fy_label})", level=1)
    doc.add_heading("QTD", level=2)
    doc.add_paragraph(qtd)
    doc.add_heading("FYTD", level=2)
    doc.add_paragraph(fytd)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def stage_at_least(required: str) -> bool:
    order = [
        "date_selection", "dates_confirmed", "data_loaded",
        "facts_generated", "facts_confirmed",
        "draft_generated", "draft_confirmed",
        "enriched", "submitted",
    ]
    current = st.session_state.get("workflow_stage", "date_selection")
    return order.index(current) >= order.index(required)


# ─────────────────────────────────────────────────────────────────────────────
#  PREPARER VIEW
# ─────────────────────────────────────────────────────────────────────────────
if role == "Preparer":
    st.title("BCOM Commodities Commentary — Preparer")

    # ── Revision banner ───────────────────────────────────────────────────────
    revision_records = logger.get_revision_requested()
    if revision_records:
        r = revision_records[-1]
        st.warning(f"**Revision requested** for {r['fy_label']} {r['quarter']} (v{r['version']}) — see changes below.")
        with st.expander("Revision workflow", expanded=True):
            tab_q, tab_f = st.tabs(["QTD Commentary", "FYTD Commentary"])
            with tab_q:
                st.markdown("**Submitted (left) vs Reviewer edits (right)**")
                render_diff(r.get("qtd_commentary_submitted", r["qtd_commentary"]),
                            r.get("qtd_commentary_reviewer_version", ""),
                            "Your submission", "Reviewer's version")
                st.text_area("Your revised QTD",
                             value=r.get("qtd_commentary_reviewer_version", r["qtd_commentary"]),
                             height=180, key="revision_qtd")
            with tab_f:
                st.markdown("**Submitted (left) vs Reviewer edits (right)**")
                render_diff(r.get("fytd_commentary_submitted", r["fytd_commentary"]),
                            r.get("fytd_commentary_reviewer_version", ""),
                            "Your submission", "Reviewer's version")
                st.text_area("Your revised FYTD",
                             value=r.get("fytd_commentary_reviewer_version", r["fytd_commentary"]),
                             height=180, key="revision_fytd")
            if st.button("Resubmit for review", type="primary"):
                logger.resubmit(r["commentary_id"],
                                st.session_state["revision_qtd"],
                                st.session_state["revision_fytd"])
                st.success("Resubmitted. Awaiting reviewer approval.")
                st.rerun()
        st.divider()

    # ── STEP 0 ────────────────────────────────────────────────────────────────
    st.subheader("Step 0 — Reporting Date")
    default_date = st.session_state.get("reporting_date", date(2026, 3, 31))
    reporting_date = st.date_input("Select reporting month-end date", value=default_date)
    qtd_start, qtd_end, fytd_start, fytd_end, fy_label, quarter = derive_periods(reporting_date)
    period_label = f"{quarter} {fy_label}"
    is_q1 = (quarter == "Q1")

    st.info(f"**QTD:** {qtd_start} → {qtd_end} | **FYTD ({fy_label}):** {fytd_start} → {fytd_end} | **Web search range:** {qtd_start} → {qtd_end}")

    if st.button("Confirm dates and load data"):
        st.session_state.update(
            reporting_date=reporting_date,
            qtd_start=qtd_start, qtd_end=qtd_end,
            fytd_start=fytd_start, fytd_end=fytd_end,
            fy_label=fy_label, quarter=quarter,
            period_label=period_label, is_q1=is_q1,
            workflow_stage="dates_confirmed",
        )
        st.rerun()

    if not stage_at_least("dates_confirmed"):
        st.stop()

    st.divider()

    # ── STEP 1 ────────────────────────────────────────────────────────────────
    st.subheader("Step 1 — Load & Aggregate Data")

    if st.button("Run Step 1: Load data"):
        with st.spinner("Loading CSV and computing period returns…"):
            try:
                df = data_loader.load_data()
                qtd_df, qtd_idx = data_loader.aggregate_period(df, st.session_state["qtd_start"], st.session_state["qtd_end"])
                fytd_df, fytd_idx = data_loader.aggregate_period(df, st.session_state["fytd_start"], st.session_state["fytd_end"])
                st.session_state.update(
                    raw_df=df, qtd_df=qtd_df, fytd_df=fytd_df,
                    qtd_index_return=qtd_idx, fytd_index_return=fytd_idx,
                    workflow_stage="data_loaded",
                )
            except Exception as e:
                st.error(f"Data loading failed: {e}")
                st.stop()
        st.rerun()

    if stage_at_least("data_loaded"):
        qtd_df = st.session_state["qtd_df"]
        n_comp = qtd_df[qtd_df["level"] == "component"].shape[0]
        n_cons = qtd_df[qtd_df["level"] == "constituent"].shape[0]
        st.success(
            f"Loaded. {n_comp} components · {n_cons} constituents | "
            f"QTD: **{fmt_pct(st.session_state['qtd_index_return'])}** | "
            f"FYTD: **{fmt_pct(st.session_state['fytd_index_return'])}**"
        )

    if not stage_at_least("data_loaded"):
        st.stop()

    st.divider()

    # ── STEP 2 ────────────────────────────────────────────────────────────────
    st.subheader("Step 2 — Generate Facts List")

    if st.button("Run Step 2: Generate facts list"):
        with st.spinner("Calling Claude to summarise performance…"):
            try:
                facts = summarizer.generate_facts_list(
                    st.session_state["qtd_df"], st.session_state["fytd_df"],
                    st.session_state["qtd_index_return"], st.session_state["fytd_index_return"],
                    st.session_state["qtd_start"], st.session_state["qtd_end"],
                    st.session_state["fytd_start"], st.session_state["fytd_end"],
                    st.session_state["fy_label"],
                )
                st.session_state["facts_list"] = facts
                st.session_state["workflow_stage"] = "facts_generated"
            except Exception as e:
                st.error(f"Summarisation failed: {e}")
                st.stop()
        st.rerun()

    if stage_at_least("facts_generated"):
        # ── Checkpoint A — Performance Dashboard ──────────────────────────────
        period_toggle = st.radio("View period", ["QTD", "FYTD"], horizontal=True, key="ckA_period")
        is_qtd     = (period_toggle == "QTD")
        view_df    = st.session_state["qtd_df"]   if is_qtd else st.session_state["fytd_df"]
        view_idx   = st.session_state["qtd_index_return"] if is_qtd else st.session_state["fytd_index_return"]
        view_start = st.session_state["qtd_start"]  if is_qtd else st.session_state["fytd_start"]
        view_end   = st.session_state["qtd_end"]    if is_qtd else st.session_state["fytd_end"]
        raw_df     = st.session_state["raw_df"]

        comp_df = view_df[view_df["level"] == "component"].copy()
        cons_df = view_df[view_df["level"] == "constituent"].copy()

        # KPI cards
        top_contrib = comp_df.loc[comp_df["period_contribution"].idxmax()]
        top_detract = comp_df.loc[comp_df["period_contribution"].idxmin()]
        k1, k2, k3 = st.columns(3)
        k1.metric("BCOM Index Return", f"{view_idx*100:+.2f}%")
        k2.metric("Top Sector Contributor", top_contrib["gs_comp_code"].title(),
                  f"{top_contrib['period_contribution']*100:+.2f}%")
        k3.metric("Top Sector Detractor", top_detract["gs_comp_code"].title(),
                  f"{top_detract['period_contribution']*100:+.2f}%", delta_color="inverse")

        st.markdown("---")
        col_left, col_right = st.columns([6, 4])

        with col_left:
            st.markdown(f"**{period_toggle} BCOM Trend & Sector Breakdown**")
            daily_contribs = data_loader.get_daily_component_contributions(raw_df, view_start, view_end)
            daily_idx_df   = data_loader.get_daily_index_returns(raw_df, view_start, view_end)

            fig = go.Figure()
            for comp in comp_df.sort_values("period_contribution", ascending=False)["gs_comp_code"]:
                cdata = daily_contribs[daily_contribs["component"] == comp]
                fig.add_trace(go.Bar(
                    name=comp.title(), x=cdata["date"],
                    y=(cdata["contribution"] * 100).round(4),
                    marker_color=COMP_COLOURS.get(comp, "#888"), opacity=0.85,
                ))
            if not daily_idx_df.empty:
                cum_ret = ((1 + daily_idx_df["return"]).cumprod() - 1) * 100
                fig.add_trace(go.Scatter(
                    name="BCOM Total Index", x=daily_idx_df["date"], y=cum_ret.round(3),
                    mode="lines", line=dict(color="#212121", width=2), yaxis="y2",
                ))
            fig.update_layout(
                barmode="relative", height=380,
                margin=dict(l=10, r=10, t=10, b=10),
                legend=dict(orientation="h", y=-0.18, x=0),
                xaxis=dict(showgrid=False),
                yaxis=dict(title="Daily Contribution (%)", zeroline=True, zerolinecolor="#ccc"),
                yaxis2=dict(title="Cumul. Return (%)", overlaying="y", side="right",
                            showgrid=False, zeroline=False),
                plot_bgcolor="white", paper_bgcolor="white",
            )
            st.plotly_chart(fig, use_container_width=True)

        with col_right:
            st.markdown("**Component Own-Based Performance Grid**")
            daily_comp_rets = data_loader.get_daily_component_returns(raw_df, view_start, view_end)
            grid_rows = []
            for _, row in comp_df.sort_values("period_contribution", ascending=False).iterrows():
                comp = row["gs_comp_code"]
                series = daily_comp_rets[daily_comp_rets["component"] == comp]["return"].tolist()
                cum    = list(((1 + pd.Series(series)).cumprod() - 1) * 100)
                vol    = float(np.std(series) * np.sqrt(252) * 100) if series else 0.0
                grid_rows.append({
                    "Sector": comp.title(),
                    "Return %":    round(row["period_return"] * 100, 2),
                    "Contrib %":   round(row["period_contribution"] * 100, 3),
                    "Trend":       cum,
                    "Vol % (ann)": round(vol, 1),
                })
            st.dataframe(
                pd.DataFrame(grid_rows),
                column_config={
                    "Return %":    st.column_config.NumberColumn("Return %",    format="%.2f%%"),
                    "Contrib %":   st.column_config.NumberColumn("Contrib %",   format="%.3f%%"),
                    "Trend":       st.column_config.LineChartColumn("Trend",     width="medium"),
                    "Vol % (ann)": st.column_config.NumberColumn("Vol % (ann)", format="%.1f%%"),
                },
                use_container_width=True, hide_index=True,
            )

            st.markdown("**Primary Drivers & Offsets**")
            drivers = cons_df.sort_values("period_contribution").copy()
            fig2 = go.Figure(go.Bar(
                x=(drivers["period_contribution"] * 100).round(4),
                y=drivers["gs_cons_code"].str.title(),
                orientation="h",
                marker_color=["#EF5350" if v < 0 else "#66BB6A" for v in drivers["period_contribution"]],
                text=(drivers["period_contribution"] * 100).map(lambda v: f"{v:+.3f}%"),
                textposition="outside", textfont=dict(size=10),
            ))
            fig2.update_layout(
                height=max(280, len(drivers) * 22),
                margin=dict(l=10, r=60, t=10, b=10),
                xaxis=dict(title="Contribution (%)", zeroline=True, zerolinecolor="#ccc", showgrid=False),
                yaxis=dict(showgrid=False, autorange="reversed"),
                plot_bgcolor="white", paper_bgcolor="white",
            )
            st.plotly_chart(fig2, use_container_width=True)

        with st.expander("LLM facts list", expanded=False):
            st.markdown(st.session_state["facts_list"])

        preparer_notes = st.text_area(
            "Optional preparer notes / corrections (passed to drafting step)",
            value=st.session_state.get("preparer_notes", ""), height=80,
        )
        st.session_state["preparer_notes"] = preparer_notes

        if st.button("Confirm and proceed to drafting", type="primary",
                     disabled=not stage_at_least("facts_generated")):
            st.session_state["workflow_stage"] = "facts_confirmed"
            st.rerun()

    if not stage_at_least("facts_confirmed"):
        st.stop()

    st.divider()

    # ── STEP 3 ────────────────────────────────────────────────────────────────
    st.subheader("Step 3 — Draft Commentary")

    if st.button("Run Step 3: Draft commentary"):
        with st.spinner("Drafting QTD and FYTD commentary (1 API call)…"):
            try:
                facts = st.session_state["facts_list"]
                if st.session_state.get("preparer_notes"):
                    facts += f"\n\nPreparer notes: {st.session_state['preparer_notes']}"
                qtd_draft, fytd_draft = drafter.draft_both(
                    facts,
                    st.session_state["period_label"],
                    st.session_state["qtd_start"], st.session_state["qtd_end"],
                    st.session_state["fy_label"],
                    st.session_state["fytd_start"], st.session_state["fytd_end"],
                    st.session_state["fy_label"], st.session_state["qtd_end"],
                    st.session_state["is_q1"],
                )
                st.session_state.update(qtd_draft=qtd_draft, fytd_draft=fytd_draft,
                                        workflow_stage="draft_generated")
            except Exception as e:
                st.error(f"Drafting failed: {e}")
                st.stop()
        st.rerun()

    if stage_at_least("draft_generated"):
        st.markdown("#### Checkpoint B — Edit Draft")
        tab_q, tab_f = st.tabs(["QTD Commentary", "FYTD Commentary"])
        with tab_q:
            st.text_area("QTD Draft (editable)", value=st.session_state.get("qtd_draft", ""),
                         height=200, key="edit_qtd")
        with tab_f:
            st.text_area("FYTD Draft (editable)", value=st.session_state.get("fytd_draft", ""),
                         height=200, key="edit_fytd")
        if st.button("Confirm edits and proceed to enrichment", type="primary"):
            st.session_state.update(qtd_draft=st.session_state["edit_qtd"],
                                    fytd_draft=st.session_state["edit_fytd"],
                                    workflow_stage="draft_confirmed")
            st.rerun()

    if not stage_at_least("draft_confirmed"):
        st.stop()

    st.divider()

    # ── STEP 4 ────────────────────────────────────────────────────────────────
    st.subheader("Step 4 — Enrich with Macro & News")
    skip_enrichment = st.checkbox(
        "Skip enrichment (use edited draft as final — saves API credits)",
        value=st.session_state.get("skip_enrichment", False),
        key="skip_enrichment_cb",
    )
    st.session_state["skip_enrichment"] = skip_enrichment

    if skip_enrichment:
        if st.button("Skip to final edit & submit", type="secondary"):
            st.session_state.update(
                qtd_enriched=st.session_state.get("qtd_draft", ""),
                fytd_enriched=st.session_state.get("fytd_draft", ""),
                workflow_stage="enriched",
            )
            st.rerun()
    else:
        if st.button("Run Step 4: Enrich with news (2 web searches)"):
            with st.spinner("Searching for commodity news and enriching commentary…"):
                try:
                    qtd_enr, fytd_enr = enricher.enrich_commentary(
                        st.session_state["qtd_draft"], st.session_state["fytd_draft"],
                        st.session_state["qtd_start"], st.session_state["qtd_end"],
                    )
                    st.session_state.update(qtd_enriched=qtd_enr, fytd_enriched=fytd_enr,
                                            workflow_stage="enriched")
                except Exception as e:
                    st.error(f"Enrichment failed: {e}")
                    st.stop()
            st.rerun()

    if stage_at_least("enriched"):
        st.markdown("#### Checkpoint C — Final Edit & Submit")
        tab_q, tab_f = st.tabs(["QTD Commentary", "FYTD Commentary"])
        with tab_q:
            st.text_area("QTD (editable)", value=st.session_state.get("qtd_enriched", ""),
                         height=200, key="final_qtd")
        with tab_f:
            st.text_area("FYTD (editable)", value=st.session_state.get("fytd_enriched", ""),
                         height=200, key="final_fytd")

        if st.button("Submit for review", type="primary"):
            if not st.session_state.get("preparer_name"):
                st.error("Please enter your name in the sidebar before submitting.")
            else:
                try:
                    cid = logger.create_record(
                        preparer=st.session_state["preparer_name"],
                        fy_label=st.session_state["fy_label"],
                        quarter=st.session_state["quarter"],
                        qtd_start=st.session_state["qtd_start"],
                        qtd_end=st.session_state["qtd_end"],
                        fytd_start=st.session_state["fytd_start"],
                        fytd_end=st.session_state["fytd_end"],
                        qtd_text=st.session_state["final_qtd"],
                        fytd_text=st.session_state["final_fytd"],
                    )
                    st.session_state.update(submitted_id=cid, workflow_stage="submitted")
                    st.success(f"Submitted (ID: {cid}). Awaiting reviewer approval.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Submission failed: {e}")

    if stage_at_least("submitted"):
        st.success(f"Commentary submitted — ID: **{st.session_state.get('submitted_id','')}**. Switch to Reviewer role to approve.")


# ─────────────────────────────────────────────────────────────────────────────
#  REVIEWER VIEW
# ─────────────────────────────────────────────────────────────────────────────
else:
    st.title("BCOM Commodities Commentary — Reviewer")

    pending = logger.get_pending()
    if not pending:
        st.info("No commentaries pending review.")
        st.stop()

    r = pending[-1]
    st.subheader(f"Pending: {r['fy_label']} {r['quarter']} (v{r['version']}) — submitted by {r['preparer']}")
    st.caption(f"QTD {r['period_qtd_start']} → {r['period_qtd_end']} | FYTD {r['period_fytd_start']} → {r['period_fytd_end']}")

    tab_q, tab_f = st.tabs(["QTD Commentary", "FYTD Commentary"])
    with tab_q:
        submitted_qtd = r.get("qtd_commentary_submitted", r["qtd_commentary"])
        col_l, col_r = st.columns(2)
        with col_l:
            st.markdown("**Submitted (read-only)**")
            st.text_area("", value=submitted_qtd, height=200, disabled=True, key="rev_qtd_left")
        with col_r:
            st.markdown("**Reviewer edits**")
            st.text_area("", value=submitted_qtd, height=200, key="rev_qtd_right")
        st.markdown("**Diff**")
        render_diff(submitted_qtd, st.session_state.get("rev_qtd_right", submitted_qtd), "Submitted", "Reviewer edits")

    with tab_f:
        submitted_fytd = r.get("fytd_commentary_submitted", r["fytd_commentary"])
        col_l, col_r = st.columns(2)
        with col_l:
            st.markdown("**Submitted (read-only)**")
            st.text_area("", value=submitted_fytd, height=200, disabled=True, key="rev_fytd_left")
        with col_r:
            st.markdown("**Reviewer edits**")
            st.text_area("", value=submitted_fytd, height=200, key="rev_fytd_right")
        st.markdown("**Diff**")
        render_diff(submitted_fytd, st.session_state.get("rev_fytd_right", submitted_fytd), "Submitted", "Reviewer edits")

    col_approve, col_return = st.columns(2)
    with col_approve:
        if st.button("Approve", type="primary", use_container_width=True):
            if not st.session_state.get("reviewer_name"):
                st.error("Please enter your name in the sidebar.")
            else:
                final_qtd  = st.session_state.get("rev_qtd_right",  submitted_qtd)
                final_fytd = st.session_state.get("rev_fytd_right", submitted_fytd)
                logger.approve(r["commentary_id"], st.session_state["reviewer_name"], final_qtd, final_fytd)
                st.success(f"Approved! ID: {r['commentary_id']}")
                period_label = f"{r['quarter']} {r['fy_label']}"
                st.download_button("Download .txt",
                    data=download_txt(final_qtd, final_fytd, period_label, r["fy_label"]),
                    file_name=f"bcom_commentary_{r['commentary_id']}.txt", mime="text/plain")
                try:
                    st.download_button("Download .docx",
                        data=download_docx(final_qtd, final_fytd, period_label, r["fy_label"]),
                        file_name=f"bcom_commentary_{r['commentary_id']}.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
                except Exception:
                    pass
                st.rerun()

    with col_return:
        if st.button("Return for revision", use_container_width=True):
            if not st.session_state.get("reviewer_name"):
                st.error("Please enter your name in the sidebar.")
            else:
                logger.return_for_revision(
                    r["commentary_id"], st.session_state["reviewer_name"],
                    st.session_state.get("rev_qtd_right", submitted_qtd),
                    st.session_state.get("rev_fytd_right", submitted_fytd),
                )
                st.warning("Returned for revision. The preparer has been notified.")
                st.rerun()
