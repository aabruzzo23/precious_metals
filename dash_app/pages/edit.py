"""
Edit Data page — governed in-app editing of a project table.

Port of app_pages/edit.py + workflows/edit.py + components/data_editor.py.
Same capability: load a table, edit permitted columns, add/delete rows, review
a change summary, then validate and write back with load_mode="replace".

Structural differences from the Streamlit version, and why:

1. The editable/locked rules and the change summary moved to core/edit_data.py.
   Both UIs now decide what may be edited from one implementation — a column
   editable here but locked in Streamlit would be a governance bug, not a
   cosmetic one.

2. st.data_editor is replaced by dash-ag-grid. The gain is not looks: Streamlit
   hands back the whole DataFrame on every interaction, while AG Grid edits in
   the browser and syncs, so a 5,000-row table costs nothing until save.

3. The session lifecycle (load / discard / post-save reset) is one callback
   driven by ctx.triggered_id, because Dash forbids two callbacks writing the
   same Output. Save signals it by bumping a store rather than clearing the
   grid itself — the same pattern layout.py uses for auth-signal.

4. Save re-reads the row count from the database rather than trusting the
   original snapshot held in the browser. The snapshot drives the change
   summary, which is cosmetic; the guard against wiping a populated table is
   not, so it is re-derived server-side.
"""

from __future__ import annotations

import dash
import pandas as pd
from dash import Input, Output, State, callback, ctx, dcc, html

import dash_ag_grid as dag

from core.edit_data import (
    SYSTEM_COLUMNS,
    compute_change_summary,
    resolve_editable_columns,
    validate_edited_frame,
)
from core.exceptions import SchemaValidationError
from dash_app import auth, theme
from dash_app.services import get_data_registry, get_security

dash.register_page(
    __name__,
    path="/edit",
    name="Edit Data",
    title="Curio — Edit Data",
    section="Workflows",
    order=2,
)


# ---------------------------------------------------------
# Grid construction
# ---------------------------------------------------------

def _editable_columns(df: pd.DataFrame, project_module, table_name: str) -> set[str]:
    """
    Which columns this table lets a user edit.

    core.edit_data.resolve_editable_columns owns the decision — this only looks
    up the project's config for it. Pulled out of _column_defs so the page can
    also tell the user when the answer is "none".
    """
    dropdowns = getattr(project_module, "COLUMN_DROPDOWNS", {}).get(table_name, {})
    editable_list = getattr(project_module, "EDITABLE_COLUMNS", {}).get(table_name, None)
    return resolve_editable_columns(df.columns, dropdowns, editable_list)


def _column_defs(
    df: pd.DataFrame,
    project_module,
    table_name: str,
    editable: set[str],
) -> list[dict]:
    """
    Translate the project's editing rules into AG Grid columnDefs.

    Takes the editable set rather than deriving it, so the grid and the message
    above it cannot disagree about what is unlocked.
    """
    dropdowns = getattr(project_module, "COLUMN_DROPDOWNS", {}).get(table_name, {})

    defs = []
    for col in df.columns:
        col_def: dict = {
            "field": col,
            "headerName": f"{col} (auto)" if col in SYSTEM_COLUMNS else col,
            "editable": col in editable,
        }
        if col in dropdowns:
            col_def["cellEditor"] = "agSelectCellEditor"
            col_def["cellEditorParams"] = {"values": list(dropdowns[col])}
        if col in editable:
            # Locked columns look identical to editable ones otherwise — the
            # only feedback would be a cell that silently refuses to open.
            col_def["cellClass"] = "curio-cell-editable"
        defs.append(col_def)
    return defs


GRID_OPTIONS = {
    "animateRows": False,
    # v33+ API: the string form ("multiple") was deprecated in 32.2.
    "rowSelection": {
        "mode": "multiRow",
        "checkboxes": True,
        "headerCheckbox": True,
    },
    # Without this, a cell still being edited when the user clicks Save never
    # commits, and the edit is silently dropped from the saved frame.
    "stopEditingWhenCellsLoseFocus": True,
    "undoRedoCellEditing": True,
    "undoRedoCellEditingLimit": 20,
}


# ---------------------------------------------------------
# Layout
# ---------------------------------------------------------

def layout(**_kwargs) -> html.Div:
    """
    Page skeleton. Every component read by a callback exists from first render.
    """
    return html.Div(
        [
            html.H2("Edit Data", className="curio-subheader"),

            # Snapshot of the loaded rows, for the change summary only.
            # Doubles this table's browser memory — acceptable for rosters,
            # and it is the same data the grid already holds.
            dcc.Store(id="edit-original"),
            # {"dataset": name} while a session is active, else None.
            dcc.Store(id="edit-session"),
            # Bumped on a successful save so the lifecycle callback can reset.
            dcc.Store(id="edit-saved-signal", data=0),

            html.Div(
                className="curio-row curio-row--2-2-1",
                children=[
                    html.Div(
                        [
                            html.Label("Select dataset to edit", className="curio-input-label"),
                            dcc.Dropdown(
                                id="edit-dataset",
                                options=[],
                                clearable=False,
                                className="curio-dropdown",
                            ),
                            theme.caption(
                                "Locked while an edit session is active. "
                                "Discard to switch datasets."
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label(" ", className="curio-input-label"),
                            html.Button(
                                "Load Dataset for Editing",
                                id="edit-load",
                                className="curio-button",
                                n_clicks=0,
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label(" ", className="curio-input-label"),
                            html.Button(
                                "Discard & Stop",
                                id="edit-discard",
                                className="curio-button curio-button--secondary",
                                n_clicks=0,
                                disabled=True,
                            ),
                        ]
                    ),
                ],
            ),

            html.Div(id="edit-status"),
            theme.divider(),

            dcc.Loading(
                html.Div(
                    id="edit-grid-wrapper",
                    className="curio-grid-wrapper",
                    style={"display": "none"},
                    children=dag.AgGrid(
                        id="edit-grid",
                        columnDefs=[],
                        rowData=[],
                        className="ag-theme-alpine-dark",
                        style={"height": 480, "width": "100%"},
                        defaultColDef={
                            "sortable": True,
                            "filter": True,
                            "resizable": True,
                            "flex": 1,
                            "minWidth": 130,
                        },
                        dashGridOptions=GRID_OPTIONS,
                    ),
                ),
                type="default",
            ),

            html.Div(
                className="curio-row curio-row--2",
                children=[
                    html.Button(
                        "Add Row", id="edit-add-row",
                        className="curio-button curio-button--secondary",
                        n_clicks=0, disabled=True,
                    ),
                    html.Button(
                        "Delete Selected Rows", id="edit-delete-rows",
                        className="curio-button curio-button--secondary",
                        n_clicks=0, disabled=True,
                    ),
                ],
            ),

            # Owned solely by add_row: it is the only callback that knows a row
            # was just created, and it clears this itself when the row is fine.
            html.Div(id="edit-add-warning"),

            html.Div(id="edit-summary"),
            html.Button(
                "Save Changes", id="edit-save",
                className="curio-button", n_clicks=0, disabled=True,
            ),
            dcc.Loading(html.Div(id="edit-feedback"), type="default"),
        ]
    )


# ---------------------------------------------------------
# Callbacks
# ---------------------------------------------------------

@callback(
    Output("edit-dataset", "options"),
    Output("edit-dataset", "value"),
    Input("selected-project", "data"),
    Input("auth-signal", "data"),
)
def populate_datasets(project_name, _auth_signal):
    """Datasets this project allows the UI to edit."""
    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return [], None

    if not get_security().can_run_task(project_name, "Edit Data"):
        return [], None

    datasets = list(getattr(project_module, "USER_EDITABLE_DATASETS", []))
    return (
        [{"label": d, "value": d} for d in datasets],
        datasets[0] if datasets else None,
    )


@callback(
    Output("edit-grid", "columnDefs"),
    Output("edit-grid", "rowData"),
    Output("edit-original", "data"),
    Output("edit-session", "data"),
    Output("edit-status", "children"),
    Output("edit-grid-wrapper", "style"),
    Input("edit-load", "n_clicks"),
    Input("edit-discard", "n_clicks"),
    Input("edit-saved-signal", "data"),
    State("edit-dataset", "value"),
    State("selected-project", "data"),
)
def session_lifecycle(_load, _discard, saved_signal, dataset, project_name):
    """
    Own the edit session: load, discard, and reset-after-save.

    One callback rather than three because Dash forbids two callbacks writing
    the same Output, and all three outcomes write the grid. ctx.triggered_id
    says which happened — this is the reactive form of the Streamlit version's
    if/elif chain over session_state.
    """
    empty = ([], [], None, None, None, {"display": "none"})
    trigger = ctx.triggered_id

    if trigger in (None, "edit-discard"):
        if trigger == "edit-discard":
            return ([], [], None, None,
                    theme.message("Edit session discarded.", "info"),
                    {"display": "none"})
        return empty

    if trigger == "edit-saved-signal":
        # data=0 is the initial value, not a save.
        if not saved_signal:
            return empty
        return ([], [], None, None, None, {"display": "none"})

    # --- load ---
    if not dataset:
        return empty

    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied as exc:
        return [], [], None, None, theme.message(str(exc), "error"), {"display": "none"}

    security = get_security()
    if not security.can_run_task(project_name, "Edit Data"):
        return ([], [], None, None,
                theme.message("Edit workflow is not permitted for this project.", "error"),
                {"display": "none"})

    if not security.can_upload_dataset(project_name, dataset):
        return ([], [], None, None,
                theme.message("You are not allowed to edit this dataset.", "error"),
                {"display": "none"})

    try:
        df = get_data_registry().get_asset(
            schema_name=project_module.SCHEMA_NAME,
            table_name=dataset,
        )
    except Exception as exc:
        return ([], [], None, None,
                theme.message(f"Could not load '{dataset}': {exc}", "error"),
                {"display": "none"})

    records = df.to_dict("records")
    editable = _editable_columns(df, project_module, dataset)

    loaded = theme.caption(
        f"{len(df):,} rows · {len(df.columns)} columns loaded from database"
    )

    if editable:
        status = html.Div(
            [
                theme.caption(f"Editing {dataset} — {', '.join(sorted(editable))} unlocked"),
                loaded,
            ]
        )
    else:
        # The read-only case is the rule working, not a failure: a table with no
        # EDITABLE_COLUMNS entry locks by default rather than opening up. But
        # without saying so, a locked grid is indistinguishable from a broken
        # one — you double-click a cell, nothing happens, and nothing explains
        # why. This is the most likely state to land in, since the dataset
        # picker defaults to the first entry in USER_EDITABLE_DATASETS, which is
        # typically a raw ingested table with nothing unlocked.
        status = html.Div(
            [
                theme.message(
                    f"'{dataset}' has no editable columns, so the grid below is "
                    f"read-only. Columns are unlocked per table by the project "
                    f"config's EDITABLE_COLUMNS (and any column with a dropdown "
                    f"in COLUMN_DROPDOWNS is always editable).",
                    "warning",
                ),
                loaded,
            ]
        )

    return (
        _column_defs(df, project_module, dataset, editable),
        records,
        records,
        {"dataset": dataset},
        status,
        {},
    )


@callback(
    Output("edit-dataset", "disabled"),
    Output("edit-load", "disabled"),
    Output("edit-discard", "disabled"),
    Output("edit-add-row", "disabled"),
    Output("edit-delete-rows", "disabled"),
    Output("edit-save", "disabled"),
    Input("edit-session", "data"),
)
def toggle_controls(session):
    """
    Lock the dataset picker during a session and gate the editing controls.

    Streamlit passed disabled=is_editing to each widget inline; here the same
    rule is one callback fanning out to six components.
    """
    active = bool(session)
    return active, active, not active, not active, not active, not active


@callback(
    Output("edit-grid", "rowTransaction"),
    Output("edit-add-warning", "children"),
    Input("edit-add-row", "n_clicks"),
    State("edit-grid", "columnDefs"),
    State("edit-session", "data"),
    State("selected-project", "data"),
    prevent_initial_call=True,
)
def add_row(n_clicks, column_defs, session, project_name):
    """
    Append a blank row, warning if it cannot be given an identity.

    A new row starts empty. If the table's merge key is locked, there is no way
    to type one in — so the row is permanently keyless, and saving it writes a
    null-key record that the pipeline merges on and upsert_archive categorises
    by. The row is still added (the config may legitimately change), but the
    user is told before they spend time filling it in.

    rowTransaction is applied by the grid and then reset to None by the
    component itself, so there is nothing to clean up here.
    """
    if not n_clicks or not column_defs:
        return dash.no_update, dash.no_update

    blank = {c["field"]: None for c in column_defs}

    warning = None
    if session:
        try:
            project_module = auth.authorized_project(project_name)
        except auth.ProjectAccessDenied:
            project_module = None

        if project_module is not None:
            key = getattr(project_module, "MERGE_KEYS", {}).get(session.get("dataset"))
            editable = {c["field"] for c in column_defs if c.get("editable")}
            if key and key not in editable:
                warning = theme.message(
                    f"'{key}' is the merge key but is locked, so this row cannot "
                    f"be identified and will fail on save. Add it to "
                    f"EDITABLE_COLUMNS to enter one.",
                    "warning",
                )

    return {"add": [blank]}, warning


@callback(
    Output("edit-grid", "deleteSelectedRows"),
    Input("edit-delete-rows", "n_clicks"),
    prevent_initial_call=True,
)
def delete_rows(n_clicks):
    """Delete checked rows. The grid resets this flag to False itself."""
    if not n_clicks:
        return dash.no_update
    return True


@callback(
    Output("edit-summary", "children"),
    Input("edit-grid", "rowData"),
    State("edit-original", "data"),
)
def render_summary(row_data, original):
    """
    Live pending-changes summary.

    rowData — not virtualRowData — is the source of truth: the grid syncs it
    back after every edit, add, and delete via forEachLeafNode, so it holds all
    rows. virtualRowData is post-filter and would under-report while a column
    filter is active.
    """
    if original is None or row_data is None:
        return None

    changes = compute_change_summary(pd.DataFrame(original), pd.DataFrame(row_data))
    if not changes["has_changes"]:
        return theme.caption("No changes detected since this dataset was loaded.")

    parts = []
    if changes["rows_added"]:
        parts.append(f"+{changes['rows_added']} row(s) added")
    if changes["rows_deleted"]:
        parts.append(f"-{changes['rows_deleted']} row(s) deleted")
    if changes["rows_modified"]:
        parts.append(f"~{changes['rows_modified']} row(s) modified")
    return theme.message(f"Pending changes: {', '.join(parts)}", "info")


@callback(
    Output("edit-feedback", "children"),
    Output("edit-saved-signal", "data"),
    Input("edit-save", "n_clicks"),
    State("edit-grid", "rowData"),
    State("edit-session", "data"),
    State("selected-project", "data"),
    State("edit-saved-signal", "data"),
    prevent_initial_call=True,
)
def save_changes(n_clicks, row_data, session, project_name, saved_signal):
    """
    Validate and persist the edited table.

    Everything here is re-derived server-side. rowData, the dataset name, and
    the session all arrive from the browser, so authorization, the empty-table
    guard, and schema validation are all recomputed rather than trusted.
    """
    if not n_clicks or not session:
        return dash.no_update, dash.no_update

    dataset = session.get("dataset")

    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied as exc:
        return theme.message(str(exc), "error"), dash.no_update

    security = get_security()
    if not security.can_run_task(project_name, "Edit Data"):
        return theme.message("Edit workflow is not permitted for this project.", "error"), dash.no_update
    if not security.can_upload_dataset(project_name, dataset):
        return theme.message("You are not allowed to edit this dataset.", "error"), dash.no_update

    edited = pd.DataFrame(row_data or [])
    registry = get_data_registry()

    # Guard against wiping a populated table. The Streamlit version compared
    # against its in-memory original; here the original lives in the browser,
    # so the row count is re-read from the database instead.
    if edited.empty:
        try:
            current = registry.get_asset(
                schema_name=project_module.SCHEMA_NAME,
                table_name=dataset,
            )
        except Exception:
            current = pd.DataFrame()
        if not current.empty:
            return theme.message(
                "The edited dataset has no rows. To intentionally clear a table, "
                "use the Ingest workflow with 'truncate_append' mode instead.",
                "error",
            ), dash.no_update

    schema = project_module.SCHEMA_MAP.get(dataset, {})
    enrichment = getattr(project_module, "ENRICHMENT_COLUMNS", {}).get(dataset, {})
    merge_key = getattr(project_module, "MERGE_KEYS", {}).get(dataset)

    try:
        validate_edited_frame(edited, schema, enrichment or None, merge_key=merge_key)
    except SchemaValidationError as exc:
        # Not just "schema": this gate also rejects a null or duplicated merge
        # key, which is a row-value problem rather than a column one.
        return theme.message(f"Validation failed: {exc}", "error"), dash.no_update

    try:
        registry.save_asset(
            schema_name=project_module.SCHEMA_NAME,
            table_name=dataset,
            df=edited,
            load_mode="replace",
        )
    except Exception as exc:
        return theme.message(f"Save failed: {exc}", "error"), dash.no_update

    return (
        theme.message(
            f"Changes saved to {project_module.SCHEMA_NAME}.{dataset}.", "success"
        ),
        (saved_signal or 0) + 1,
    )
