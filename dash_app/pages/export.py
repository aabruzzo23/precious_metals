"""
Export Data page — download a project's curated tables as CSV or Excel.

Port of app_pages/export.py + components/exporter.py. Same capability: pick a
dataset from the project's EXPORTABLE_ASSETS, preview it, and download it as CSV
or Excel.

The one real translation from Streamlit: st.download_button hands bytes to a
widget; Dash has no such widget. Instead a dcc.Download component sits in the
layout and a callback fires dcc.send_data_frame(df.to_csv / df.to_excel, ...)
into it. Same outcome, different mechanism.

Security, as on every page: the download callback re-derives authorization
server-side — auth.authorized_project, then can_run_task("Export Data"), then
can_export_dataset — because the dataset name arrives from the browser and the
shell's gate does not stop this page's callbacks from firing.
"""

from __future__ import annotations

import dash
import pandas as pd
from dash import Input, Output, State, callback, dcc, html

import dash_ag_grid as dag

from dash_app import auth, theme
from dash_app.services import get_data_registry, get_security

dash.register_page(
    __name__,
    path="/export",
    name="Export Data",
    title="Curio — Export Data",
    section="Workflows",
    order=3,
)

_EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _excel_safe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Make a frame writable to Excel.

    openpyxl cannot write timezone-aware datetimes, and every table carries a
    tz-aware updated_at stamp. Convert any such column to UTC and drop the tz —
    the instant is preserved, just expressed tz-naive. CSV needs none of this,
    which is why it only runs on the Excel path.
    """
    out = df.copy()
    for col in out.columns:
        if isinstance(out[col].dtype, pd.DatetimeTZDtype):
            out[col] = out[col].dt.tz_convert("UTC").dt.tz_localize(None)
    return out


# ---------------------------------------------------------
# Layout
# ---------------------------------------------------------

def layout(**_kwargs) -> html.Div:
    """Skeleton — every component a callback reads exists from first render."""
    return html.Div(
        [
            html.H2("Export Data", className="curio-subheader"),
            theme.caption("Download a curated dataset for use outside Curio."),
            html.Div(
                className="curio-row curio-row--2-2-1",
                children=[
                    html.Div(
                        [
                            html.Label("Dataset", className="curio-input-label"),
                            dcc.Dropdown(
                                id="export-dataset",
                                options=[],
                                clearable=False,
                                className="curio-dropdown",
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label("Format", className="curio-input-label"),
                            dcc.Dropdown(
                                id="export-format",
                                options=[
                                    {"label": "Excel (.xlsx)", "value": "excel"},
                                    {"label": "CSV (.csv)", "value": "csv"},
                                ],
                                value="excel",
                                clearable=False,
                                className="curio-dropdown",
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label(" ", className="curio-input-label"),
                            html.Button(
                                "Download",
                                id="export-button",
                                className="curio-button",
                                n_clicks=0,
                                disabled=True,
                            ),
                        ]
                    ),
                ],
            ),
            dcc.Loading(html.Div(id="export-preview"), type="default"),
            html.Div(id="export-feedback"),
            # The browser save is triggered by writing into this component.
            dcc.Download(id="export-download"),
        ]
    )


# ---------------------------------------------------------
# Callbacks
# ---------------------------------------------------------

@callback(
    Output("export-dataset", "options"),
    Output("export-dataset", "value"),
    Input("selected-project", "data"),
    Input("auth-signal", "data"),
)
def populate_datasets(project_name, _auth_signal):
    """List the datasets this project allows to be exported."""
    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return [], None

    if not get_security().can_run_task(project_name, "Export Data"):
        return [], None

    assets = list(getattr(project_module, "EXPORTABLE_ASSETS", []))
    return (
        [{"label": a, "value": a} for a in assets],
        assets[0] if assets else None,
    )


@callback(
    Output("export-preview", "children"),
    Output("export-button", "disabled"),
    Input("export-dataset", "value"),
    State("selected-project", "data"),
)
def preview_dataset(dataset, project_name):
    """Show a row count and a short preview of the chosen dataset."""
    if not dataset:
        return theme.message("Select a dataset to export.", "info"), True

    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return theme.message("Select and unlock a project first.", "info"), True

    if not get_security().can_export_dataset(project_name, dataset):
        return theme.message(f"You are not allowed to export '{dataset}'.", "error"), True

    try:
        df = get_data_registry().get_asset(
            schema_name=project_module.SCHEMA_NAME, table_name=dataset
        )
    except Exception:
        # A declared-but-not-yet-created table (e.g. before a pipeline has run).
        return (
            theme.message(
                f"'{dataset}' has no data yet — nothing to export.", "warning"
            ),
            True,
        )

    if df.empty:
        return theme.message(f"'{dataset}' is empty — nothing to export.", "warning"), True

    preview = html.Div(
        [
            theme.caption(f"{len(df):,} rows · {len(df.columns)} columns"),
            html.Div(
                className="curio-grid-wrapper",
                children=dag.AgGrid(
                    id="export-preview-grid",
                    rowData=df.head(12).to_dict("records"),
                    columnDefs=[{"field": c, "headerName": c} for c in df.columns],
                    className="ag-theme-alpine-dark",
                    style={"height": 260, "width": "100%"},
                    defaultColDef={"sortable": True, "resizable": True, "flex": 1, "minWidth": 110},
                    dashGridOptions={"animateRows": False, "suppressCellFocus": True},
                ),
            ),
        ]
    )
    return preview, False


@callback(
    Output("export-download", "data"),
    Output("export-feedback", "children"),
    Input("export-button", "n_clicks"),
    State("export-dataset", "value"),
    State("export-format", "value"),
    State("selected-project", "data"),
    prevent_initial_call=True,
)
def download(n_clicks, dataset, file_format, project_name):
    """
    Serialize the dataset and stream it to the browser.

    Every check is re-derived here: the dataset, format, and project all arrive
    from the client, so authorization and export permission are re-proven before
    a single row is read.
    """
    if not n_clicks or not dataset:
        return dash.no_update, dash.no_update

    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied as exc:
        return dash.no_update, theme.message(str(exc), "error")

    security = get_security()
    if not security.can_run_task(project_name, "Export Data"):
        return dash.no_update, theme.message("Export is not permitted for this project.", "error")
    if not security.can_export_dataset(project_name, dataset):
        return dash.no_update, theme.message(f"You are not allowed to export '{dataset}'.", "error")

    try:
        df = get_data_registry().get_asset(
            schema_name=project_module.SCHEMA_NAME, table_name=dataset
        )
    except Exception as exc:
        return dash.no_update, theme.message(f"Could not read '{dataset}': {exc}", "error")

    if df.empty:
        return dash.no_update, theme.message(f"'{dataset}' is empty — nothing to export.", "warning")

    try:
        if file_format == "csv":
            payload = dcc.send_data_frame(df.to_csv, f"{dataset}.csv", index=False)
        else:
            payload = dcc.send_data_frame(
                _excel_safe(df).to_excel, f"{dataset}.xlsx",
                sheet_name=dataset[:31] or "Sheet1",   # Excel caps sheet names at 31 chars
                index=False,
            )
    except Exception as exc:
        return dash.no_update, theme.message(f"Export failed: {exc}", "error")

    fmt_label = "Excel" if file_format != "csv" else "CSV"
    return payload, theme.message(
        f"Exported {len(df):,} rows from {dataset} as {fmt_label}.", "success"
    )
