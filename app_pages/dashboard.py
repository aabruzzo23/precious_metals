"""
Dashboard page — workforce readiness overview.

Displays:
    - Top-level status metrics (total, OH, IN, OUT, readiness %)
    - Department headcount bar chart + status donut chart
    - Department breakdown table
    - Inbound and outbound detail panels
    - Pipeline DAG diagram
    - Recent deltas/anomalies
    - Table inventory
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app_pages.context import get_page_context
from components.theme import render_status_card
from workflows.sync import _render_dag_diagram


# ---------------------------------------------------------
# Theme constants for charts (match app's dark teal theme)
# ---------------------------------------------------------
_CHART_BG = "rgba(0,0,0,0)"
_CHART_TEXT = "#e5edf7"
_CHART_GRID = "rgba(255,255,255,0.06)"
_STATUS_COLORS = {
    "OH": "#14b8a6",   # teal
    "IN": "#3b82f6",   # blue
    "OUT": "#f59e0b",  # amber
}
_DEPT_COLOR_SEQUENCE = [
    "#14b8a6", "#3b82f6", "#8b5cf6", "#f59e0b",
    "#ec4899", "#06b6d4", "#84cc16", "#f43f5e",
]


def _dark_layout(fig, **overrides) -> None:
    """Apply the dark theme layout to a Plotly figure."""
    defaults = dict(
        plot_bgcolor=_CHART_BG,
        paper_bgcolor=_CHART_BG,
        font_color=_CHART_TEXT,
        font_size=12,
        margin=dict(l=20, r=20, t=40, b=20),
        showlegend=True,
        legend=dict(
            bgcolor=_CHART_BG,
            bordercolor="rgba(255,255,255,0.06)",
            borderwidth=1,
        ),
    )
    defaults.update(overrides)
    fig.update_layout(**defaults)


# ---------------------------------------------------------
# Data loading
# ---------------------------------------------------------

def _load_table_safe(data_registry, schema: str, table: str) -> pd.DataFrame:
    """
    Load a table from the DB, returning an empty DataFrame if it doesn't exist.

    Auto-uppercases column names on load so legacy lowercase tables (from
    before the UPPERCASE refactor) still work without a manual re-sync.
    """
    try:
        df = data_registry.get_asset(schema_name=schema, table_name=table)
        if df.empty:
            return pd.DataFrame()
        # Normalize column names to UPPERCASE (idempotent — already-uppercase
        # columns stay unchanged).
        df.columns = [c.upper() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame()


# ---------------------------------------------------------
# Top metrics
# ---------------------------------------------------------

def _render_top_metrics(master: pd.DataFrame, status_report: pd.DataFrame) -> None:
    """Render the top-level status metric cards."""
    total = len(master) if not master.empty else 0

    oh_count = 0
    in_count = 0
    out_count = 0
    oh_pct = 0.0

    if not status_report.empty:
        for _, row in status_report.iterrows():
            status = row.get("STATUS", "")
            count = int(row.get("COUNT", 0))
            if status == "OH":
                oh_count = count
                oh_pct = float(row.get("PERCENTAGE", 0))
            elif status == "IN":
                in_count = count
            elif status == "OUT":
                out_count = count

    col1, col2, col3, col4, col5 = st.columns(5, gap="small")

    with col1:
        render_status_card("Total Personnel", str(total), large_value=True)
    with col2:
        render_status_card("On Hand", f"{oh_count}")
    with col3:
        render_status_card("Inbound", f"{in_count}")
    with col4:
        render_status_card("Outbound", f"{out_count}")
    with col5:
        render_status_card("Overall Readiness", f"{oh_pct}%", large_value=True)


# ---------------------------------------------------------
# Charts
# ---------------------------------------------------------

def _render_department_bar_chart(dept_summary: pd.DataFrame) -> None:
    """Horizontal bar chart showing headcount by department with status stacking."""
    if dept_summary.empty:
        st.caption("No department data available.")
        return

    # Melt into long format for stacked bar.
    melted = dept_summary.melt(
        id_vars=["DEPARTMENT"],
        value_vars=["OH_COUNT", "IN_COUNT", "OUT_COUNT"],
        var_name="status_type",
        value_name="count",
    )

    label_map = {"OH_COUNT": "On Hand", "IN_COUNT": "Inbound", "OUT_COUNT": "Outbound"}
    color_map = {"On Hand": _STATUS_COLORS["OH"], "Inbound": _STATUS_COLORS["IN"], "Outbound": _STATUS_COLORS["OUT"]}
    melted["status_type"] = melted["status_type"].map(label_map)

    fig = px.bar(
        melted,
        x="count",
        y="DEPARTMENT",
        color="status_type",
        orientation="h",
        title="Headcount by Department",
        color_discrete_map=color_map,
        barmode="stack",
    )

    fig.update_yaxes(title="", gridcolor=_CHART_GRID)
    fig.update_xaxes(title="Headcount", gridcolor=_CHART_GRID)
    _dark_layout(fig, legend_title_text="")

    st.plotly_chart(fig, use_container_width=True)


def _render_status_donut(status_report: pd.DataFrame) -> None:
    """Donut chart showing OH / IN / OUT proportions."""
    if status_report.empty:
        st.caption("No status data available.")
        return

    colors = [_STATUS_COLORS.get(s, "#94a3b8") for s in status_report["STATUS"]]

    fig = go.Figure(data=[go.Pie(
        labels=status_report["STATUS"],
        values=status_report["COUNT"],
        hole=0.5,
        marker=dict(colors=colors, line=dict(color=_CHART_BG, width=2)),
        textinfo="label+percent",
        textfont=dict(color=_CHART_TEXT),
        hovertemplate="<b>%{label}</b><br>Count: %{value}<br>%{percent}<extra></extra>",
    )])

    _dark_layout(fig, title="Personnel Status", showlegend=False)

    st.plotly_chart(fig, use_container_width=True)


def _render_readiness_bar_chart(scorecard: pd.DataFrame) -> None:
    """Bar chart showing readiness % per department with overall line."""
    if scorecard.empty:
        st.caption("No readiness data available.")
        return

    fig = go.Figure()

    # Per-department readiness bars.
    fig.add_trace(go.Bar(
        x=scorecard["DEPARTMENT"],
        y=scorecard["READINESS_PCT"],
        marker_color=_STATUS_COLORS["OH"],
        name="Department Readiness",
        text=scorecard["READINESS_PCT"].apply(lambda x: f"{x}%"),
        textposition="outside",
        textfont=dict(color=_CHART_TEXT),
    ))

    # Overall readiness line.
    overall = scorecard["OVERALL_OH_PCT"].iloc[0] if not scorecard.empty else 0
    fig.add_hline(
        y=overall,
        line_dash="dash",
        line_color="#f59e0b",
        annotation_text=f"Overall: {overall}%",
        annotation_position="top right",
        annotation_font_color="#f59e0b",
    )

    fig.update_yaxes(
        title="Readiness %",
        range=[0, 110],
        gridcolor=_CHART_GRID,
    )
    fig.update_xaxes(title="", gridcolor=_CHART_GRID)
    _dark_layout(fig, title="Readiness by Department", showlegend=False)

    st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------
# Tables and panels
# ---------------------------------------------------------

def _render_department_table(dept_summary: pd.DataFrame) -> None:
    """Render the department breakdown as a styled table."""
    if dept_summary.empty:
        st.caption("No department data available. Run Sync Data first.")
        return

    display = dept_summary.copy()

    display["readiness"] = (
        display["OH_COUNT"] / display["TOTAL_HEADCOUNT"].replace(0, 1) * 100
    ).round(1).astype(str) + "%"

    display = display.rename(columns={
        "DEPARTMENT": "Department",
        "TOTAL_HEADCOUNT": "Total",
        "OH_COUNT": "On Hand",
        "IN_COUNT": "Inbound",
        "OUT_COUNT": "Outbound",
        "readiness": "Readiness",
    })

    st.dataframe(
        display[["Department", "Total", "On Hand", "Inbound", "Outbound", "Readiness"]],
        use_container_width=True,
        hide_index=True,
    )


def _render_inbound_outbound(master: pd.DataFrame) -> None:
    """Render side-by-side panels showing inbound and outbound personnel."""
    if master.empty:
        return

    col_in, col_out = st.columns(2)

    with col_in:
        st.markdown("**Inbound (Arriving)**")
        inbound = master[master.get("STATUS") == "IN"]
        if inbound.empty:
            st.caption("No inbound personnel.")
        else:
            for _, row in inbound.iterrows():
                name = row.get("ENTITY_NAME", "Unknown")
                origin = row.get("ORIGIN_LOCATION", "")
                arrival = row.get("EXPECTED_ARRIVAL", "")
                origin_text = f" from {origin}" if pd.notna(origin) and origin else ""
                arrival_text = f" — arriving {arrival}" if pd.notna(arrival) and arrival else ""
                st.caption(f"**{name}**{origin_text}{arrival_text}")

    with col_out:
        st.markdown("**Outbound (Departing)**")
        outbound = master[master.get("STATUS") == "OUT"]
        if outbound.empty:
            st.caption("No outbound personnel.")
        else:
            for _, row in outbound.iterrows():
                name = row.get("ENTITY_NAME", "Unknown")
                dest = row.get("DESTINATION", "")
                dep_date = row.get("DEPARTURE_DATE", "")
                dest_text = f" to {dest}" if pd.notna(dest) and dest else ""
                date_text = f" — departs {dep_date}" if pd.notna(dep_date) and dep_date else ""
                st.caption(f"**{name}**{dest_text}{date_text}")


def _render_deltas(deltas: pd.DataFrame) -> None:
    """Render recent deltas/anomalies from the last pipeline run."""
    if deltas.empty:
        st.caption("No anomalies detected in the last sync.")
        return

    for _, row in deltas.iterrows():
        name = row.get("ENTITY_NAME", "Unknown")
        source = row.get("SOURCE_SHEET", "")
        issue = row.get("ISSUE", "")
        st.caption(f"**{name}** ({source}) — {issue}")


# ---------------------------------------------------------
# Filter-aware aggregation
# ---------------------------------------------------------

def _compute_filtered_aggregations(
    filtered_master: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Recompute department_summary, status_report, and readiness_scorecard
    from a filtered master roster so charts reflect the active filters.
    """
    if filtered_master.empty:
        dept = pd.DataFrame(columns=["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "IN_COUNT", "OUT_COUNT"])
        status = pd.DataFrame(columns=["STATUS", "COUNT", "PERCENTAGE"])
        score = pd.DataFrame(columns=["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "READINESS_PCT", "OVERALL_OH_PCT"])
        return dept, status, score

    # Department summary.
    headcount = (
        filtered_master.groupby("DEPARTMENT", dropna=False)
        .agg(TOTAL_HEADCOUNT=("ENTITY_ID", "count"))
        .reset_index()
    )
    status_pivot = (
        filtered_master.groupby(["DEPARTMENT", "STATUS"], dropna=False)
        .size().unstack(fill_value=0).reset_index()
    )
    dept = headcount.merge(status_pivot, on="DEPARTMENT", how="left")
    for col, alias in [("OH", "OH_COUNT"), ("IN", "IN_COUNT"), ("OUT", "OUT_COUNT")]:
        if col in dept.columns:
            dept = dept.rename(columns={col: alias})
        else:
            dept[alias] = 0
    dept = dept[["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT", "IN_COUNT", "OUT_COUNT"]]

    # Status report.
    total = len(filtered_master)
    status = (
        filtered_master.groupby("STATUS", dropna=False)
        .size().reset_index(name="COUNT")
    )
    status["PERCENTAGE"] = (status["COUNT"] / total * 100).round(1)

    # Readiness scorecard.
    score = dept[["DEPARTMENT", "TOTAL_HEADCOUNT", "OH_COUNT"]].copy()
    score["READINESS_PCT"] = (
        score["OH_COUNT"] / score["TOTAL_HEADCOUNT"].replace(0, 1) * 100
    ).round(1)
    oh_row = status[status["STATUS"] == "OH"]
    overall = oh_row["PERCENTAGE"].iloc[0] if not oh_row.empty else 0.0
    score["OVERALL_OH_PCT"] = overall

    return dept, status, score


# ---------------------------------------------------------
# Main dashboard page
# ---------------------------------------------------------

def page():
    security, data_registry, _, project_name, project_module = get_page_context()

    if not project_module:
        st.info("Select a project from the sidebar to begin.")
        return

    schema = project_module.SCHEMA_NAME

    # Dashboard header with "Updated as of" timestamp in the upper right.
    col_title, col_updated = st.columns([3, 1])
    with col_title:
        st.subheader("Dashboard")
    with col_updated:
        last_updated = data_registry.get_last_updated_timestamp(
            schema_name=schema,
            table_name="master_roster",
        )
        if last_updated is None:
            updated_text = "No data yet"
        elif hasattr(last_updated, "strftime"):
            updated_text = last_updated.strftime("%Y-%m-%d")
        else:
            updated_text = str(last_updated)
        st.markdown(
            f"<div style='text-align: right; color: #d1ddef; "
            f"font-size: 0.85rem; padding-top: 0.5rem;'>"
            f"<strong>Current as of:</strong> {updated_text}"
            f"</div>",
            unsafe_allow_html=True,
        )

    # Load data.
    master = _load_table_safe(data_registry, schema, "master_roster")
    deltas = _load_table_safe(data_registry, schema, "master_roster_deltas")

    # ---------------------------------------------------------
    # Filters
    # ---------------------------------------------------------
    if not master.empty:
        col_f1, col_f2, col_f3 = st.columns([2, 2, 1])

        with col_f1:
            all_depts = sorted(master["DEPARTMENT"].dropna().unique())
            selected_depts = st.multiselect(
                "Department",
                options=all_depts,
                default=all_depts,
            )

        with col_f2:
            all_statuses = sorted(master["STATUS"].dropna().unique())
            selected_statuses = st.multiselect(
                "Status",
                options=all_statuses,
                default=all_statuses,
            )

        with col_f3:
            st.caption("")  # spacing
            st.caption(f"Showing {len(selected_depts)} dept(s), {len(selected_statuses)} status(es)")

        # Apply filters.
        filtered = master[
            master["DEPARTMENT"].isin(selected_depts)
            & master["STATUS"].isin(selected_statuses)
        ]
    else:
        filtered = master

    # Recompute aggregations from filtered data.
    dept_summary, status_report, scorecard = _compute_filtered_aggregations(filtered)

    # ---------------------------------------------------------
    # Top metrics (reflect filters)
    # ---------------------------------------------------------
    _render_top_metrics(filtered, status_report)

    st.divider()

    # ---------------------------------------------------------
    # Charts: department bar + status donut (side by side)
    # ---------------------------------------------------------
    col_bar, col_donut = st.columns([3, 2], gap="large")

    with col_bar:
        _render_department_bar_chart(dept_summary)

    with col_donut:
        _render_status_donut(status_report)

    # ---------------------------------------------------------
    # Readiness chart (full width)
    # ---------------------------------------------------------
    _render_readiness_bar_chart(scorecard)

    st.divider()

    # ---------------------------------------------------------
    # Department table + inbound/outbound
    # ---------------------------------------------------------
    col_dept, col_movement = st.columns([3, 2], gap="large")

    with col_dept:
        st.markdown("**Department Breakdown**")
        _render_department_table(dept_summary)

    with col_movement:
        _render_inbound_outbound(filtered)

    st.divider()

    # ---------------------------------------------------------
    # Pipeline DAG + Deltas (side by side)
    # ---------------------------------------------------------
    col_dag, col_deltas = st.columns([3, 2], gap="large")

    with col_dag:
        st.markdown("**Pipeline Overview**")
        _render_dag_diagram(project_module)

    with col_deltas:
        st.markdown("**Recent Deltas**")
        _render_deltas(deltas)

    st.divider()

    # ---------------------------------------------------------
    # Master Roster view
    # ---------------------------------------------------------
    with st.expander(f"Master Roster ({len(filtered):,} rows)"):
        if filtered.empty:
            st.caption("No master roster data available. Run Sync Data first.")
        else:
            st.dataframe(
                filtered,
                use_container_width=True,
                hide_index=True,
            )
