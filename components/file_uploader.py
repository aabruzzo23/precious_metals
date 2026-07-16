# ---------------------------------------------------------
# components/file_uploader.py
# ---------------------------------------------------------
"""
Purpose:
    Reusable upload components for CSV/Excel ingestion.

Components:
    uploader_component
        Single-table upload workflow.
        Returns (uploaded_df, target_table, load_mode).

    multi_sheet_uploader_component
        Multi-sheet Excel upload workflow driven by SHEET_MAP.
        Returns (table_dfs, load_mode) where table_dfs is
        {table_name: DataFrame} for each matched sheet.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.preview import render_raw_preview
from core.validators import validate_dataframe_columns
from data_access.extract import read_excel_sheets


# ---------------------------------------------------------
# Load mode descriptions
# ---------------------------------------------------------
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

# Base modes available for all tables.
_BASE_LOAD_MODES = ["fail", "truncate_append", "append", "replace"]


# ---------------------------------------------------------
# Private helpers
# ---------------------------------------------------------
def _render_panel_title(title: str, caption: str | None = None) -> None:
    """
    Small helper to keep section headers visually consistent.
    """
    st.markdown(f"{title}")
    if caption:
        st.caption(caption)


def _read_uploaded_file(uploaded_file) -> pd.DataFrame:
    """
    Read the uploaded file into a pandas DataFrame.

    Notes
    -----
    - Supports CSV and XLSX
    - Raises ValueError for unsupported types
    """
    file_name = uploaded_file.name.lower()

    if file_name.endswith(".csv"):
        return pd.read_csv(uploaded_file)

    if file_name.endswith(".xlsx"):
        return pd.read_excel(uploaded_file)

    raise ValueError("Unsupported file type. Please upload a CSV or XLSX file.")


def _render_dataset_summary(df: pd.DataFrame) -> None:
    """
    Show a compact top-line summary of the uploaded dataset.
    """
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Rows", f"{len(df):,}")

    with col2:
        st.metric("Columns", f"{len(df.columns):,}")

    with col3:
        memory_kb = int(df.memory_usage(deep=True).sum() / 1024)
        st.metric("Approx Size", f"{memory_kb:,} KB")


def _render_expected_schema(expected_schema: dict[str, str]) -> None:
    """
    Display the target schema in a friendly way.
    """
    schema_df = pd.DataFrame(
        {
            "column_name": list(expected_schema.keys()),
            "expected_dtype": list(expected_schema.values()),
        }
    )

    with st.expander("View expected schema", expanded=False):
        st.dataframe(schema_df, use_container_width=True, hide_index=True)


def _get_load_modes_for_table(
    table_name: str,
    merge_keys: dict[str, str] | None = None,
) -> list[str]:
    """
    Return the list of load modes available for a given table.

    upsert_archive is only offered when the table has a MERGE_KEY defined.
    """
    modes = list(_BASE_LOAD_MODES)
    if merge_keys and table_name in merge_keys:
        modes.append("upsert_archive")
    return modes


# ---------------------------------------------------------
# Single-table uploader
# ---------------------------------------------------------
def uploader_component(
    editable_datasets: list[str],
    schema_map: dict,
    merge_keys: dict[str, str] | None = None,
):
    """
    Render a polished single-table upload workflow.

    Parameters
    ----------
    editable_datasets:
        List of dataset/table names this project allows the user to upload into.

    schema_map:
        Dict of dataset_name -> schema definition.

    merge_keys:
        Optional dict of table_name -> key column name.
        Tables with a merge key get the additional 'upsert_archive' load mode.

    Returns
    -------
    tuple
        (uploaded_df, target_table, load_mode)
    """
    _render_panel_title(
        "Choose a destination dataset, select the load behavior, and upload a source file.",
    )

    if not editable_datasets:
        st.warning("No editable datasets are configured for this project.")
        return None, None, None

    target_table = st.selectbox(
        "Choose Target Dataset",
        options=editable_datasets,
        help="This determines which project-managed table the uploaded data will be written into.",
    )

    expected_schema = schema_map.get(target_table, {})

    # Build available load modes (conditionally includes upsert_archive).
    available_modes = _get_load_modes_for_table(target_table, merge_keys)

    load_mode = st.selectbox(
        "Load Mode",
        options=available_modes,
        index=1,
        help=LOAD_MODE_HELP.get(available_modes[1] if len(available_modes) > 1 else available_modes[0]),
    )

    st.caption(LOAD_MODE_HELP[load_mode])

    # Show key column info when upsert_archive is selected.
    if load_mode == "upsert_archive" and merge_keys:
        key_col = merge_keys.get(target_table, "N/A")
        st.info(f"Upsert key column: **{key_col}**")

    _render_expected_schema(expected_schema)

    # Key includes a counter so the widget resets after a successful save.
    upload_counter = st.session_state.get("_upload_counter", 0)

    uploaded_file = st.file_uploader(
        "Upload CSV or Excel File",
        type=["csv", "xlsx"],
        help="Supported file types: .csv and .xlsx",
        key=f"_file_uploader_{upload_counter}",
    )

    if uploaded_file is None:
        st.info("Upload a file to begin preview and validation.")
        return None, None, load_mode

    try:
        df = _read_uploaded_file(uploaded_file)

        # Reset pointer in case the uploaded object is reused later.
        uploaded_file.seek(0)

        st.success(f"Loaded file: {uploaded_file.name}")
        _render_dataset_summary(df)

        st.markdown("#### Uploaded Data Preview")
        render_raw_preview(df, rows=12)

        st.markdown("#### Validation")
        validate_dataframe_columns(df, expected_schema)
        st.success("Column validation passed.")

        return df, target_table, load_mode

    except Exception as exc:
        st.error(f"Upload validation failed: {exc}")
        return None, target_table, load_mode


# ---------------------------------------------------------
# Multi-sheet uploader
# ---------------------------------------------------------
def multi_sheet_uploader_component(
    sheet_map: dict[str, str],
    schema_map: dict,
    merge_keys: dict[str, str] | None = None,
):
    """
    Render a multi-sheet Excel upload workflow.

    One Excel file is uploaded, sheets are mapped to tables via SHEET_MAP,
    and each matched sheet is validated against its schema independently.

    Parameters
    ----------
    sheet_map:
        Mapping of Excel sheet names to target table names.

    schema_map:
        Dict of table_name -> schema definition.

    merge_keys:
        Optional dict of table_name -> key column. Used to determine
        whether upsert_archive is available as a load mode.

    Returns
    -------
    tuple
        (table_dfs, load_mode) where table_dfs is {table_name: DataFrame}
        or (None, load_mode) if no file uploaded or validation fails.
    """
    _render_panel_title(
        "Upload a multi-sheet Excel file. Sheets are auto-mapped to "
        "database tables based on the project's SHEET_MAP configuration.",
    )

    # Show the sheet-to-table mapping.
    with st.expander("View sheet mapping", expanded=False):
        mapping_df = pd.DataFrame(
            {
                "Excel Sheet": list(sheet_map.keys()),
                "Target Table": list(sheet_map.values()),
            }
        )
        st.dataframe(mapping_df, use_container_width=True, hide_index=True)

    # Determine available load modes (upsert_archive if ANY mapped table has a merge key).
    any_merge = merge_keys and any(
        t in merge_keys for t in sheet_map.values()
    )
    available_modes = list(_BASE_LOAD_MODES)
    if any_merge:
        available_modes.append("upsert_archive")

    load_mode = st.selectbox(
        "Load Mode (applies to all sheets)",
        options=available_modes,
        index=1,
        help=LOAD_MODE_HELP.get(available_modes[1] if len(available_modes) > 1 else available_modes[0]),
    )

    st.caption(LOAD_MODE_HELP[load_mode])

    upload_counter = st.session_state.get("_upload_counter", 0)

    uploaded_file = st.file_uploader(
        "Upload Multi-Sheet Excel File",
        type=["xlsx"],
        help="Upload an .xlsx file containing the expected sheet names.",
        key=f"_multi_file_uploader_{upload_counter}",
    )

    if uploaded_file is None:
        st.info("Upload an Excel file to begin preview and validation.")
        return None, load_mode

    try:
        table_dfs = read_excel_sheets(uploaded_file, sheet_map)

        # Reset pointer.
        uploaded_file.seek(0)

        st.success(
            f"Loaded file: {uploaded_file.name} — "
            f"{len(table_dfs)} sheet(s) matched"
        )

        # Show which sheets were matched vs missed.
        all_target_tables = set(sheet_map.values())
        matched_tables = set(table_dfs.keys())
        missed_tables = all_target_tables - matched_tables

        if missed_tables:
            st.warning(
                f"The following tables had no matching sheet in the file: "
                f"{', '.join(sorted(missed_tables))}"
            )

        # Validate and preview each matched sheet.
        all_valid = True
        for table_name, df in table_dfs.items():
            st.markdown(f"#### {table_name}")

            _render_dataset_summary(df)

            expected_schema = schema_map.get(table_name, {})
            if expected_schema:
                try:
                    validate_dataframe_columns(df, expected_schema)
                    st.success(f"Column validation passed for '{table_name}'.")
                except Exception as exc:
                    st.error(f"Validation failed for '{table_name}': {exc}")
                    all_valid = False

            render_raw_preview(df, rows=8)

        if not all_valid:
            st.error("Fix the validation errors above before saving.")
            return None, load_mode

        return table_dfs, load_mode

    except Exception as exc:
        st.error(f"Multi-sheet upload failed: {exc}")
        return None, load_mode
