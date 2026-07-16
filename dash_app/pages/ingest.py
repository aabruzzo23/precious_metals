"""
Ingest Data page — upload a CSV or Excel file into a project table.

Port of app_pages/ingest.py + workflows/ingest.py. Same capability:
    - Upload a CSV or .xlsx file
    - Excel files matching the project's SHEET_MAP auto-split into several
      tables; everything else lands in one chosen table
    - Column normalization + schema validation before any write
    - All load modes, including upsert_archive where a merge key exists

Structural differences from the Streamlit version, and why:

1. st.file_uploader hands the server a file object. dcc.Upload instead hands
   the callback a base64 data URI and the filename as separate props, so
   _decode() rebuilds the file-like object the extract helpers expect.

2. The Streamlit flow leaned on session_state (_upload_counter, _ingest_message)
   to survive st.rerun. Dash re-renders from callbacks, so neither is needed —
   "upload another file" just clears the upload's contents.

3. The file is parsed on preview and again on save, rather than parking the
   frames in a dcc.Store between the two. A Store lives in the browser, so
   caching there would ship the whole file back and forth and — worse — mean
   saving whatever the client returned rather than what was validated.

4. Every callback that touches project data calls auth.authorized_project()
   itself, and the save path re-checks can_upload_dataset() per table. The
   shell's gate hides this page but does not stop its callbacks from firing,
   and the target table name arrives from the browser.
"""

from __future__ import annotations

import base64
import io

import dash
import pandas as pd
from dash import Input, Output, State, callback, dcc, html

import dash_ag_grid as dag

from core.validators import normalize_columns_to_schema, validate_dataframe_columns
from dash_app import auth, theme
from dash_app.services import get_data_registry, get_security

dash.register_page(
    __name__,
    path="/ingest",
    name="Ingest Data",
    title="Curio — Ingest Data",
    section="Workflows",
    order=1,
)


# Mirrors LOAD_MODE_HELP in components/file_uploader.py. Duplicated rather than
# imported because that module pulls in streamlit at import time.
LOAD_MODE_HELP = {
    "fail": "Stop if the destination table already exists.",
    "truncate_append": "Clear existing rows, then load the new file.",
    "append": "Add uploaded rows to the existing table.",
    "replace": "Drop and recreate the destination table from this file.",
    "upsert_archive": (
        "Match on key column: update existing rows, archive missing rows, "
        "and re-activate returning records with preserved enrichment data."
    ),
}

_DEFAULT_LOAD_MODE = "truncate_append"

# Cap decoded upload size. dcc.Upload POSTs the file through the callback body,
# so without a ceiling a large workbook just stalls the request with no feedback.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class IngestError(Exception):
    """A user-facing problem with the upload. Rendered, not raised to Dash."""


# ---------------------------------------------------------
# Parsing
# ---------------------------------------------------------

def _decode(contents: str) -> bytes:
    """
    Turn a dcc.Upload data URI ("data:<mime>;base64,<payload>") into raw bytes.
    """
    _, _, payload = contents.partition(",")
    return base64.b64decode(payload)


def _parse_upload(contents: str, filename: str, project_module, target_table: str):
    """
    Read an upload into {table_name: DataFrame}, normalized to each schema.

    Auto-detects the multi-sheet path exactly as the Streamlit workflow does:
    an .xlsx whose sheet names match the project's SHEET_MAP routes by sheet
    name, and anything else lands in target_table.

    Returns
    -------
    (table_dfs, is_multi_sheet)
    """
    raw = _decode(contents)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise IngestError(
            f"File is {len(raw) / 1024 / 1024:.1f} MB, over the "
            f"{MAX_UPLOAD_BYTES // 1024 // 1024} MB upload limit."
        )

    name = (filename or "").lower()
    if not name.endswith((".csv", ".xlsx")):
        raise IngestError("Unsupported file type. Upload a .csv or .xlsx file.")

    is_excel = name.endswith(".xlsx")
    sheet_map = getattr(project_module, "SHEET_MAP", {})

    # --- Path A: multi-sheet Excel matching SHEET_MAP ---
    if is_excel and sheet_map:
        from data_access.extract import read_excel_sheets

        try:
            table_dfs = read_excel_sheets(
                io.BytesIO(raw),
                sheet_map,
                header_rows=getattr(project_module, "SHEET_HEADER_ROWS", {}) or None,
                string_columns=getattr(project_module, "STRING_COLUMNS", {}) or None,
                row_filters=getattr(project_module, "ROW_FILTERS", {}) or None,
            )
            return _normalize_all(table_dfs, project_module), True
        except ValueError:
            # No mapped sheet names present — fall through to single-table.
            pass

    # --- Path B: single table (CSV, or Excel with no SHEET_MAP match) ---
    if not target_table:
        raise IngestError("Choose a target dataset for this file.")

    from data_access.extract import resolve_string_dtype

    reader = pd.read_excel if is_excel else pd.read_csv

    # Resolve STRING_COLUMNS before the real read so identifier columns stay
    # text: without this pandas infers int and "0211" loads as 211.
    wanted_str = getattr(project_module, "STRING_COLUMNS", {}).get(target_table, [])
    dtype = None
    if wanted_str:
        header = reader(io.BytesIO(raw), nrows=0)
        dtype = resolve_string_dtype(header.columns, wanted_str)

    try:
        df = reader(io.BytesIO(raw), dtype=dtype)
    except Exception as exc:
        raise IngestError(f"Could not read {filename}: {exc}") from exc

    return _normalize_all({target_table: df}, project_module), False


def _normalize_all(table_dfs: dict[str, pd.DataFrame], project_module):
    """
    Case-normalize each frame's columns to its schema.

    Source files vary in casing (ENTITY_ID, entity_id, Entity_Id); this renames
    them to canonical form so validation compares like with like.
    """
    normalized = {}
    for table_name, df in table_dfs.items():
        expected = project_module.SCHEMA_MAP.get(table_name, {})
        normalized[table_name] = (
            normalize_columns_to_schema(df, expected) if expected else df
        )
    return normalized


def _validation_errors(table_dfs, project_module) -> dict[str, str]:
    """Validate every frame, collecting failures as {table: message}."""
    errors = {}
    for table_name, df in table_dfs.items():
        expected = project_module.SCHEMA_MAP.get(table_name, {})
        if not expected:
            continue
        try:
            validate_dataframe_columns(df, expected)
        except Exception as exc:
            errors[table_name] = str(exc)
    return errors


def _available_load_modes(project_module, tables) -> list[str]:
    """
    upsert_archive is only meaningful for tables with a configured merge key.
    """
    merge_keys = getattr(project_module, "MERGE_KEYS", {})
    modes = list(LOAD_MODE_HELP.keys())
    if not any(t in merge_keys for t in tables):
        modes = [m for m in modes if m != "upsert_archive"]
    return modes


# ---------------------------------------------------------
# Saving
# ---------------------------------------------------------

def _save_table(registry, project_module, table_name, df, load_mode):
    """
    Write one table. Returns the upsert summary for upsert_archive, else None.

    Port of workflows/ingest.py::_save_single_table.
    """
    enrichment = getattr(project_module, "ENRICHMENT_COLUMNS", {}).get(table_name, {})

    # Enrichment columns are created empty here and filled in later via Edit
    # Data — they are never expected in the uploaded file.
    df = df.copy()
    for col_name in enrichment:
        if col_name not in df.columns:
            df[col_name] = pd.NA

    if load_mode == "upsert_archive":
        merge_keys = getattr(project_module, "MERGE_KEYS", {})
        return registry.upsert_with_archive(
            schema_name=project_module.SCHEMA_NAME,
            table_name=table_name,
            uploaded_df=df,
            key_column=merge_keys[table_name],
            enrichment_columns=enrichment or None,
        )

    registry.save_asset(
        schema_name=project_module.SCHEMA_NAME,
        table_name=table_name,
        df=df,
        load_mode=load_mode,
    )
    return None


# ---------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------

def _preview_grid(df: pd.DataFrame, grid_id: str, rows: int = 8) -> html.Div:
    return html.Div(
        className="curio-grid-wrapper",
        children=dag.AgGrid(
            id=grid_id,
            rowData=df.head(rows).to_dict("records"),
            columnDefs=[{"field": c, "headerName": c} for c in df.columns],
            className="ag-theme-alpine-dark",
            style={"height": 260, "width": "100%"},
            defaultColDef={"sortable": True, "resizable": True, "flex": 1, "minWidth": 110},
            dashGridOptions={"animateRows": False, "suppressCellFocus": True},
        ),
    )


def _upsert_summary(table_name: str, summary: dict[str, int]) -> html.Div:
    return html.Div(
        [
            html.Div(table_name, className="curio-section-label"),
            html.Div(
                className="curio-row curio-row--metrics",
                children=[
                    theme.status_card("Updated", f"{summary['updated']:,}"),
                    theme.status_card("Archived", f"{summary['archived']:,}"),
                    theme.status_card("Re-activated", f"{summary['reactivated']:,}"),
                    theme.status_card("New", f"{summary['new']:,}"),
                ],
            ),
        ]
    )


# ---------------------------------------------------------
# Layout
# ---------------------------------------------------------

def layout(**_kwargs) -> html.Div:
    """
    Page skeleton. No data access here — callbacks fill it in.

    Every component a callback reads is created here rather than by another
    callback, so nothing can fire against a not-yet-rendered input.
    """
    return html.Div(
        [
            html.H2("Ingest Data", className="curio-subheader"),
            html.Div(
                className="curio-row curio-row--2-2-1",
                children=[
                    html.Div(
                        [
                            html.Label("Choose Target Dataset", className="curio-input-label"),
                            dcc.Dropdown(
                                id="ingest-target",
                                options=[],
                                clearable=False,
                                className="curio-dropdown",
                            ),
                            theme.caption(
                                "Multi-sheet Excel files matching the project's sheet "
                                "map auto-route by sheet name and ignore this."
                            ),
                        ]
                    ),
                    html.Div(
                        [
                            html.Label("Load Mode", className="curio-input-label"),
                            dcc.Dropdown(
                                id="ingest-load-mode",
                                options=[
                                    {"label": m, "value": m} for m in LOAD_MODE_HELP
                                ],
                                value=_DEFAULT_LOAD_MODE,
                                clearable=False,
                                className="curio-dropdown",
                            ),
                            html.Div(id="ingest-load-mode-help"),
                        ]
                    ),
                ],
            ),
            dcc.Upload(
                id="ingest-upload",
                className="curio-upload",
                multiple=False,
                accept=".csv,.xlsx",
                children=html.Div(
                    [
                        html.Strong("Drag and drop a file"),
                        html.Span(" or click to browse — CSV or Excel (.xlsx)"),
                    ]
                ),
            ),
            dcc.Loading(html.Div(id="ingest-preview"), type="default"),
            html.Div(
                className="curio-row curio-row--2",
                children=[
                    html.Button(
                        "Save to Database",
                        id="ingest-save",
                        className="curio-button",
                        n_clicks=0,
                        disabled=True,
                    ),
                    html.Button(
                        "Clear",
                        id="ingest-clear",
                        className="curio-button curio-button--secondary",
                        n_clicks=0,
                    ),
                ],
            ),
            dcc.Loading(html.Div(id="ingest-feedback"), type="default"),
        ]
    )


# ---------------------------------------------------------
# Callbacks
# ---------------------------------------------------------

@callback(
    Output("ingest-target", "options"),
    Output("ingest-target", "value"),
    Input("selected-project", "data"),
    Input("auth-signal", "data"),
)
def populate_targets(project_name, _auth_signal):
    """List the datasets this project allows the UI to write into."""
    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return [], None

    datasets = list(getattr(project_module, "USER_EDITABLE_DATASETS", []))
    return (
        [{"label": d, "value": d} for d in datasets],
        datasets[0] if datasets else None,
    )


@callback(
    Output("ingest-load-mode-help", "children"),
    Input("ingest-load-mode", "value"),
)
def render_load_mode_help(load_mode):
    return theme.caption(LOAD_MODE_HELP.get(load_mode, ""))


@callback(
    Output("ingest-upload", "contents"),
    Input("ingest-clear", "n_clicks"),
    prevent_initial_call=True,
)
def clear_upload(_n_clicks):
    """
    Reset the form. Replaces the Streamlit "_upload_counter" trick, which
    existed only to force st.file_uploader to forget its file across a rerun.
    """
    return None


@callback(
    Output("ingest-preview", "children"),
    Output("ingest-load-mode", "options"),
    Output("ingest-load-mode", "value"),
    Output("ingest-save", "disabled"),
    Input("ingest-upload", "contents"),
    Input("ingest-target", "value"),
    State("ingest-upload", "filename"),
    State("ingest-load-mode", "value"),
    State("selected-project", "data"),
)
def render_preview(contents, target_table, filename, load_mode, project_name):
    """
    Parse the upload and show what would be written, without writing anything.
    """
    all_modes = [{"label": m, "value": m} for m in LOAD_MODE_HELP]
    keep = dash.no_update

    if not contents:
        return theme.message("Upload a file to begin.", "info"), all_modes, keep, True

    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied:
        return theme.message("Select and unlock a project first.", "info"), all_modes, keep, True

    try:
        table_dfs, is_multi_sheet = _parse_upload(
            contents, filename, project_module, target_table
        )
    except IngestError as exc:
        return theme.message(str(exc), "error"), all_modes, keep, True
    except Exception as exc:
        return theme.message(f"Could not read this file: {exc}", "error"), all_modes, keep, True

    modes = _available_load_modes(project_module, table_dfs.keys())
    mode_options = [{"label": m, "value": m} for m in modes]

    # Narrowing the options does not clear a now-invalid selection, so a mode
    # left over from a previous target (e.g. upsert_archive, then a file for a
    # table with no merge key) would linger and only fail at save.
    if load_mode not in modes:
        load_mode = _DEFAULT_LOAD_MODE if _DEFAULT_LOAD_MODE in modes else modes[0]
    else:
        load_mode = keep

    blocks = []

    if is_multi_sheet:
        blocks.append(
            theme.message(
                f"Detected multi-sheet Excel — {len(table_dfs)} sheet(s) matched to "
                f"tables. The target dataset selection was ignored.",
                "success",
            )
        )
    else:
        blocks.append(
            theme.message(f"Loaded {filename} → {target_table}", "success")
        )

    errors = _validation_errors(table_dfs, project_module)

    for table_name, df in table_dfs.items():
        error = errors.get(table_name)
        blocks.append(
            theme.expander(
                f"{table_name} — {len(df):,} rows, {len(df.columns)} columns"
                + ("  (validation failed)" if error else ""),
                [
                    theme.message(f"Validation failed: {error}", "error")
                    if error
                    else theme.message("Column validation passed.", "success"),
                    _preview_grid(df, f"ingest-preview-grid-{table_name}"),
                ],
                open=bool(error) or len(table_dfs) == 1,
            )
        )

    if errors:
        blocks.append(
            theme.message("Fix the validation errors above before saving.", "error")
        )

    return html.Div(blocks), mode_options, load_mode, bool(errors)


@callback(
    Output("ingest-feedback", "children"),
    Input("ingest-save", "n_clicks"),
    State("ingest-upload", "contents"),
    State("ingest-upload", "filename"),
    State("ingest-target", "value"),
    State("ingest-load-mode", "value"),
    State("selected-project", "data"),
    prevent_initial_call=True,
)
def save_upload(n_clicks, contents, filename, target_table, load_mode, project_name):
    """
    Write the upload to the database.

    Re-parses and re-validates rather than trusting anything the preview
    callback produced: the contents, target, and load mode all arrive from the
    browser, so authorization and validation are re-derived here on the server.
    """
    if not n_clicks or not contents:
        return dash.no_update

    try:
        project_module = auth.authorized_project(project_name)
    except auth.ProjectAccessDenied as exc:
        return theme.message(str(exc), "error")

    try:
        table_dfs, _ = _parse_upload(contents, filename, project_module, target_table)
    except IngestError as exc:
        return theme.message(str(exc), "error")

    errors = _validation_errors(table_dfs, project_module)
    if errors:
        return theme.message(
            "Validation failed: " + "; ".join(f"{t}: {e}" for t, e in errors.items()),
            "error",
        )

    if load_mode not in _available_load_modes(project_module, table_dfs.keys()):
        return theme.message(f"Load mode '{load_mode}' is not available here.", "error")

    security = get_security()
    for table_name in table_dfs:
        if not security.can_upload_dataset(project_name, table_name):
            return theme.message(
                f"You are not allowed to upload into '{table_name}'.", "error"
            )

    registry = get_data_registry()
    summaries = []
    try:
        for table_name, df in table_dfs.items():
            summary = _save_table(registry, project_module, table_name, df, load_mode)
            if summary:
                summaries.append(_upsert_summary(table_name, summary))
    except Exception as exc:
        return theme.message(f"Save failed: {exc}", "error")

    saved = ", ".join(table_dfs)
    return html.Div(
        [
            theme.message(
                f"Saved {saved} to {project_module.SCHEMA_NAME} using '{load_mode}'.",
                "success",
            ),
            *summaries,
        ]
    )
