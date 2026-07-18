"""
Dashboard page — workforce readiness overview.

Port of app_pages/dashboard.py. Same content:
    - Top-level status metrics (total, OH, IN, OUT, readiness %)
    - Department headcount bar chart + status donut chart
    - Department breakdown table
    - Inbound and outbound detail panels
    - Pipeline DAG diagram
    - Recent deltas/anomalies
    - Master roster grid

Structural differences from the Streamlit version, and why:

1. Data loading and aggregation moved to core/dashboard_data.py. Both UIs now
   compute the same numbers from one implementation instead of two.

2. The Streamlit page re-read the database on every widget interaction, because
   any interaction re-ran the whole script. Here the roster is loaded once per
   (project, refresh) into a dcc.Store, and filtering is a pure transform over
   that cached frame. Changing a filter no longer hits Postgres.

3. Every callback that returns project data calls auth.authorized_project()
   first. The shell's auth gate hides this page but does not stop its callbacks
   from firing, so the guard has to live here too.
"""

from __future__ import annotations

import dash
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Input, Output, callback, dcc, html

import dash_ag_grid as dag

from core.dashboard_data import (
    compute_filtered_aggregations,
    extract_top_metrics,
    format_last_updated,
    load_table_safe,
)
from dash_app import auth, theme
from dash_app.dag_view import dag_diagram
from dash_app.services import get_data_registry

dash.register_page(
    __name__,
    path="/",
    name="Dashboard",
    title="Curio — Dashboard",
    section="Overview",
    order=0,
)


# ---------------------------------------------------------
# Grid helpers
# ---------------------------------------------------------

def _grid(df: pd.DataFrame, grid_id: str, height: int = 320) -> html.Div:
    """
    Render a read-only dataframe grid.

    Replaces st.dataframe. dash-ag-grid rather than dash_table here so the
    read-only grids and the editable Edit-page grid share one component and one
    set of theme variables.
    """
    return html.Div(
        className="curio-grid-wrapper",
        children=dag.AgGrid(
            id=grid_id,
            rowData=df.to_dict("records"),
            columnDefs=[{"field": c, "headerName": c} for c in df.columns],
            className="ag-theme-alpine-dark",
            style={"height": height, "width": "100%"},
            defaultColDef={
                "sortable": True,
                "filter": True,
                "resizable": True,
                "flex": 1,
                "minWidth": 110,
            },
            dashGridOptions={"animateRows": False, "suppressCellFocus": True},
        ),
    )


# ---------------------------------------------------------
# Charts
# ---------------------------------------------------------

def _department_bar_chart(dept_summary: pd.DataFrame):
    """Horizontal bar chart showing headcount by department with status stacking."""
    if dept_summary.empty:
        return None

    melted = dept_summary.melt(
        id_vars=["DEPARTMENT"],
        value_vars=["OH_COUNT", "IN_COUNT", "OUT_COUNT"],
        var_name="status_type",
        value_name="count",
    )

    label_map = {"OH_COUNT": "On Hand", "IN_COUNT": "Inbound", "OUT_COUNT": "Outbound"}
    color_map = {
        "On Hand": theme.STATUS_COLORS["OH"],
        "Inbound": theme.STATUS_COLORS["IN"],
        "Outbound": theme.STATUS_COLORS["OUT"],
    }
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

    # gridcolor now comes from the "curio" Plotly template (dash_app/theme.py).
    fig.update_yaxes(title="")
    fig.update_xaxes(title="Headcount")
    theme.apply_dark_layout(fig, legend_title_text="")
    return fig


def _status_donut(status_report: pd.DataFrame):
    """Donut chart showing OH / IN / OUT proportions."""
    if status_report.empty:
        return None

    colors = [theme.STATUS_COLORS.get(s, "#94a3b8") for s in status_report["STATUS"]]

    fig = go.Figure(
        data=[
            go.Pie(
                labels=status_report["STATUS"],
                values=status_report["COUNT"],
                hole=0.5,
                marker=dict(colors=colors, line=dict(color=theme.CHART_BG, width=2)),
                textinfo="label+percent",
                textfont=dict(color=theme.CHART_TEXT),
                hovertemplate="<b>%{label}</b><br>Count: %{value}<br>%{percent}<extra></extra>",
            )
        ]
    )

    theme.apply_dark_layout(fig, title="Personnel Status", showlegend=False)
    return fig


def _readiness_bar_chart(scorecard: pd.DataFrame):
    """Bar chart showing readiness % per department with overall line."""
    if scorecard.empty:
        return None

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=scorecard["DEPARTMENT"],
            y=scorecard["READINESS_PCT"],
            marker_color=theme.STATUS_COLORS["OH"],
            name="Department Readiness",
            text=scorecard["READINESS_PCT"].apply(lambda x: f"{x}%"),
            textposition="outside",
            textfont=dict(color=theme.CHART_TEXT),
        )
    )

    overall = scorecard["OVERALL_OH_PCT"].iloc[0] if not scorecard.empty else 0
    fig.add_hline(
        y=overall,
        line_dash="dash",
        line_color="#f59e0b",
        annotation_text=f"Overall: {overall}%",
        annotation_position="top right",
        annotation_font_color="#f59e0b",
    )

    fig.update_yaxes(title="Readiness %", range=[0, 110])
    fig.update_xaxes(title="")
    theme.apply_dark_layout(fig, title="Readiness by Department", showlegend=False)
    return fig


def _figure_or_caption(fig, empty_text: str):
    """Render a figure, or a muted caption when there is nothing to plot."""
    if fig is None:
        return theme.caption(empty_text)
    return dcc.Graph(figure=fig, config={"displayModeBar": False})


# ---------------------------------------------------------
# Panels
# ---------------------------------------------------------

def _department_table(dept_summary: pd.DataFrame):
    """Department breakdown grid."""
    if dept_summary.empty:
        return theme.caption("No department data available. Run Sync Data first.")

    display = dept_summary.copy()
    display["readiness"] = (
        display["OH_COUNT"] / display["TOTAL_HEADCOUNT"].replace(0, 1) * 100
    ).round(1).astype(str) + "%"

    display = display.rename(
        columns={
            "DEPARTMENT": "Department",
            "TOTAL_HEADCOUNT": "Total",
            "OH_COUNT": "On Hand",
            "IN_COUNT": "Inbound",
            "OUT_COUNT": "Outbound",
            "readiness": "Readiness",
        }
    )
    display = display[
        ["Department", "Total", "On Hand", "Inbound", "Outbound", "Readiness"]
    ]
    return _grid(display, grid_id="dept-grid", height=300)


def _movement_panel(master: pd.DataFrame):
    """Side-by-side inbound / outbound personnel panels."""
    if master.empty:
        return None

    def _rows(subset: pd.DataFrame, empty_text: str, build_line) -> list:
        if subset.empty:
            return [theme.caption(empty_text)]
        return [theme.caption(build_line(row)) for _, row in subset.iterrows()]

    def _inbound_line(row) -> str:
        name = row.get("ENTITY_NAME", "Unknown")
        origin = row.get("ORIGIN_LOCATION", "")
        arrival = row.get("EXPECTED_ARRIVAL", "")
        origin_text = f" from {origin}" if pd.notna(origin) and origin else ""
        arrival_text = f" — arriving {arrival}" if pd.notna(arrival) and arrival else ""
        return f"{name}{origin_text}{arrival_text}"

    def _outbound_line(row) -> str:
        name = row.get("ENTITY_NAME", "Unknown")
        dest = row.get("DESTINATION", "")
        dep_date = row.get("DEPARTURE_DATE", "")
        dest_text = f" to {dest}" if pd.notna(dest) and dest else ""
        date_text = f" — departs {dep_date}" if pd.notna(dep_date) and dep_date else ""
        return f"{name}{dest_text}{date_text}"

    inbound = master[master.get("STATUS") == "IN"]
    outbound = master[master.get("STATUS") == "OUT"]

    return html.Div(
        className="curio-row curio-row--2",
        children=[
            html.Div(
                [html.Div("Inbound (Arriving)", className="curio-section-label")]
                + _rows(inbound, "No inbound personnel.", _inbound_line)
            ),
            html.Div(
                [html.Div("Outbound (Departing)", className="curio-section-label")]
                + _rows(outbound, "No outbound personnel.", _outbound_line)
            ),
        ],
    )


def _deltas_panel(deltas: pd.DataFrame):
    """Recent deltas/anomalies from the last pipeline run."""
    if deltas.empty:
        return theme.caption("No anomalies detected in the last sync.")

    return html.Div(
        [
            theme.caption(
                f"{row.get('ENTITY_NAME', 'Unknown')} "
                f"({row.get('SOURCE_SHEET', '')}) — {row.get('ISSUE', '')}"
            )
            for _, row in deltas.iterrows()
        ]
    )


def _dag_panel(project_module):
    """Pipeline DAG diagram. Styling lives in assets/curio.css."""
    diagram = dag_diagram(project_module)
    if diagram is None:
        return theme.caption("No pipelines configured.")
    return diagram


# ---------------------------------------------------------
# Layout
# ---------------------------------------------------------

def layout(**_kwargs):
    """
    Page layout.

    Dash calls this on navigation. It renders only the skeleton — no data access
    happens here, because at import/navigation time we have no authenticated
    request context to gate on. The callbacks below fill it in.
    """
    return html.Div(
        [
            # Roster cached per (project, refresh) so filter changes do not re-query.
            dcc.Store(id="dashboard-roster"),
            dcc.Store(id="dashboard-deltas"),
            html.Div(
                className="curio-row curio-row--title",
                children=[
                    html.H2("Dashboard", className="curio-subheader"),
                    html.Div(id="dashboard-updated"),
                ],
            ),
            # The dropdowns must exist at initial render, not be created by a
            # callback: render_dashboard_body reads their value alongside
            # dashboard-roster, and would fire against a not-yet-created
            # dropdown. Callbacks fill in options/value instead.
            html.Div(
                id="dashboard-filters",
                className="curio-row curio-row--2-2-1",
                style={"display": "none"},
                children=[
                    html.Div(
                        [
                            html.Label("Department", className="curio-input-label"),
                            dcc.Dropdown(
                                id="filter-department",
                                options=[],
                                value=[],
                                multi=True,
                                className="curio-dropdown",
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label("Status", className="curio-input-label"),
                            dcc.Dropdown(
                                id="filter-status",
                                options=[],
                                value=[],
                                multi=True,
                                className="curio-dropdown",
                            ),
                        ]
                    ),
                    html.Div(id="filter-summary"),
                ],
            ),
            html.Div(id="dashboard-body"),
        ]
    )


# ---------------------------------------------------------
# Callbacks
# ---------------------------------------------------------

@callback(
    Output("dashboard-roster", "data"),
    Output("dashboard-deltas", "data"),
    Output("dashboard-updated", "children"),
    Input("selected-project", "data"),
    Input("auth-signal", "data"),
)
def load_dashboard_data(project_name, _auth_signal):
    """
    Load the roster once per project selection / unlock.

    Guarded: an unauthenticated session gets empty frames, not data. auth-signal
    is an Input so the page populates immediately after an unlock without
    needing a navigation.
    """
    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return None, None, None

    # A project with its own DASHBOARD does not use these roster stores — its
    # dashboard loads whatever tables it needs. Short-circuit so this callback
    # never queries master_roster for a project that has no such table (which
    # would also make get_last_updated_timestamp below throw).
    if getattr(project_module, "DASHBOARD", None) is not None:
        return None, None, None

    registry = get_data_registry()
    schema = project_module.SCHEMA_NAME

    master = load_table_safe(registry, schema, "master_roster")
    deltas = load_table_safe(registry, schema, "master_roster_deltas")

    last_updated = registry.get_last_updated_timestamp(
        schema_name=schema,
        table_name="master_roster",
    )

    updated = html.Div(
        [html.Strong("Current as of: "), format_last_updated(last_updated)],
        className="curio-updated",
    )

    # to_dict("records") rather than to_json: dcc.Store serializes to JSON
    # anyway, and records round-trip through pd.DataFrame() cleanly.
    return master.to_dict("records"), deltas.to_dict("records"), updated


@callback(
    Output("filter-department", "options"),
    Output("filter-department", "value"),
    Output("filter-status", "options"),
    Output("filter-status", "value"),
    Output("dashboard-filters", "style"),
    Input("dashboard-roster", "data"),
)
def render_filters(roster_records):
    """
    Populate the department / status filters from whatever data loaded.

    Port of the st.multiselect block. Defaults to everything selected, matching
    the Streamlit behavior of `default=all_depts`. The row stays hidden until
    there is something to filter.
    """
    hidden = ([], [], [], [], {"display": "none"})

    if not roster_records:
        return hidden

    master = pd.DataFrame(roster_records)
    if master.empty or "DEPARTMENT" not in master.columns:
        return hidden

    all_depts = sorted(master["DEPARTMENT"].dropna().unique())
    all_statuses = sorted(master["STATUS"].dropna().unique())

    return (
        [{"label": d, "value": d} for d in all_depts],
        all_depts,
        [{"label": s, "value": s} for s in all_statuses],
        all_statuses,
        {},
    )


@callback(
    Output("filter-summary", "children"),
    Input("filter-department", "value"),
    Input("filter-status", "value"),
)
def render_filter_summary(depts, statuses):
    return theme.caption(
        f"Showing {len(depts or [])} dept(s), {len(statuses or [])} status(es)"
    )


@callback(
    Output("dashboard-body", "children"),
    Input("dashboard-roster", "data"),
    Input("dashboard-deltas", "data"),
    Input("filter-department", "value"),
    Input("filter-status", "value"),
    Input("selected-project", "data"),
)
def render_dashboard_body(roster_records, delta_records, depts, statuses, project_name):
    """
    Render everything below the filters.

    Re-guarded rather than trusting dashboard-roster: that Store lives in the
    browser, so its contents are client-supplied by the time they arrive here.
    The guard is what makes rendering from it safe.
    """
    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return None

    # Per-project dashboard override. A project may supply DASHBOARD in its
    # config — a callable (project_module, registry) -> Dash component — and it
    # renders in place of the built-in roster dashboard below. Absent it, every
    # roster-shaped project (Alpha and any future one) gets the default, so this
    # hook adds a capability without changing the existing path.
    build_dashboard = getattr(project_module, "DASHBOARD", None)
    if build_dashboard is not None:
        return build_dashboard(project_module, get_data_registry())

    master = pd.DataFrame(roster_records or [])
    deltas = pd.DataFrame(delta_records or [])

    if master.empty:
        filtered = master
    else:
        filtered = master[
            master["DEPARTMENT"].isin(depts or [])
            & master["STATUS"].isin(statuses or [])
        ]

    dept_summary, status_report, scorecard = compute_filtered_aggregations(filtered)
    metrics = extract_top_metrics(filtered, status_report)

    return html.Div(
        [
            # Top metrics.
            html.Div(
                className="curio-row curio-row--metrics",
                children=[
                    theme.status_card("Total Personnel", str(metrics["total"]), large_value=True),
                    theme.status_card("On Hand", f"{metrics['oh_count']}"),
                    theme.status_card("Inbound", f"{metrics['in_count']}"),
                    theme.status_card("Outbound", f"{metrics['out_count']}"),
                    theme.status_card("Overall Readiness", f"{metrics['oh_pct']}%", large_value=True),
                ],
            ),
            theme.divider(),
            # Charts.
            html.Div(
                className="curio-row curio-row--3-2",
                children=[
                    _figure_or_caption(
                        _department_bar_chart(dept_summary),
                        "No department data available.",
                    ),
                    _figure_or_caption(
                        _status_donut(status_report),
                        "No status data available.",
                    ),
                ],
            ),
            _figure_or_caption(
                _readiness_bar_chart(scorecard),
                "No readiness data available.",
            ),
            theme.divider(),
            # Department table + movement.
            html.Div(
                className="curio-row curio-row--3-2",
                children=[
                    html.Div(
                        [
                            html.Div("Department Breakdown", className="curio-section-label"),
                            _department_table(dept_summary),
                        ]
                    ),
                    html.Div(_movement_panel(filtered)),
                ],
            ),
            theme.divider(),
            # DAG + deltas.
            html.Div(
                className="curio-row curio-row--3-2",
                children=[
                    html.Div(
                        [
                            html.Div("Pipeline Overview", className="curio-section-label"),
                            _dag_panel(project_module),
                        ]
                    ),
                    html.Div(
                        [
                            html.Div("Recent Deltas", className="curio-section-label"),
                            _deltas_panel(deltas),
                        ]
                    ),
                ],
            ),
            theme.divider(),
            # Master roster.
            theme.expander(
                f"Master Roster ({len(filtered):,} rows)",
                _grid(filtered, grid_id="roster-grid", height=420)
                if not filtered.empty
                else theme.caption("No master roster data available. Run Sync Data first."),
            ),
        ]
    )
