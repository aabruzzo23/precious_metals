"""
Ingest Data workflow.

Handles file upload (CSV or multi-sheet Excel), schema validation,
enrichment column injection, and save to database. Supports all load
modes including upsert_archive.

Auto-detects whether an uploaded Excel file matches the project's
SHEET_MAP and routes to multi-sheet or single-table processing
accordingly — no user mode selection needed.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from services.security_management import SecurityManagement
from services.data_registry import DataRegistry
from components.file_uploader import LOAD_MODE_HELP, _render_dataset_summary
from components.preview import render_raw_preview
from core.validators import validate_dataframe_columns, normalize_columns_to_schema
from components.messages import show_success, show_error, show_warning, show_info


# ---------------------------------------------------------
# Private helpers
# ---------------------------------------------------------

def _inject_enrichment_columns(
    df: pd.DataFrame,
    table_name: str,
    project_module,
) -> pd.DataFrame:
    """
    Add enrichment columns (with null values) to a DataFrame before saving.

    Enrichment columns are defined in project config's ENRICHMENT_COLUMNS.
    They are populated later via the Edit Data workflow, not during upload.
    """
    enrichment = getattr(project_module, "ENRICHMENT_COLUMNS", {}).get(
        table_name, {}
    )
    if enrichment:
        for col_name in enrichment:
            if col_name not in df.columns:
                df[col_name] = pd.NA
    return df


def _render_upsert_summary(summary: dict[str, int]) -> None:
    """
    Render the upsert_archive result as status metrics.
    """
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Updated", f"{summary['updated']:,}")
    with col2:
        st.metric("Archived", f"{summary['archived']:,}")
    with col3:
        st.metric("Re-activated", f"{summary['reactivated']:,}")
    with col4:
        st.metric("New", f"{summary['new']:,}")


def _save_single_table(
    data_registry: DataRegistry,
    project_module,
    table_name: str,
    df: pd.DataFrame,
    load_mode: str,
) -> dict[str, int] | None:
    """
    Save a single table using the appropriate strategy based on load_mode.

    Returns the upsert summary dict for upsert_archive mode, else None.
    """
    df = _inject_enrichment_columns(df, table_name, project_module)

    if load_mode == "upsert_archive":
        merge_keys = getattr(project_module, "MERGE_KEYS", {})
        enrichment = getattr(project_module, "ENRICHMENT_COLUMNS", {}).get(
            table_name, {}
        )
        return data_registry.upsert_with_archive(
            schema_name=project_module.SCHEMA_NAME,
            table_name=table_name,
            uploaded_df=df,
            key_column=merge_keys[table_name],
            enrichment_columns=enrichment or None,
        )
    else:
        data_registry.save_asset(
            schema_name=project_module.SCHEMA_NAME,
            table_name=table_name,
            df=df,
            load_mode=load_mode,
        )
        return None


# ---------------------------------------------------------
# Main workflow
# ---------------------------------------------------------

def run_ingest_data_workflow(
    security: SecurityManagement,
    data_registry: DataRegistry,
    selected_project_name: str,
    project_module,
):
    """
    Execute the 'Ingest Data' workflow.

    Supports two upload paths (auto-detected):
        1. Multi-sheet Excel upload driven by SHEET_MAP.
        2. Single-table upload (CSV or Excel with no SHEET_MAP match).

    Both paths support all load modes including upsert_archive.
    """
    st.subheader("Ingest Data")

    # ---------------------------------------------------------
    # Post-save confirmation screen
    # ---------------------------------------------------------
    if st.session_state.get("_ingest_message"):
        msg = st.session_state.get("_ingest_message")
        if msg["type"] == "success":
            show_success(msg["text"])
        else:
            show_error(msg["text"])

        if st.button("Upload Another File"):
            st.session_state.pop("_ingest_message", None)
            st.rerun()
        return

    merge_keys = getattr(project_module, "MERGE_KEYS", {})
    sheet_map = getattr(project_module, "SHEET_MAP", {})

    upload_counter = st.session_state.get("_upload_counter", 0)

    # ---------------------------------------------------------
    # TARGET SELECTION (single-table uploads)
    # Chosen up front so validation has a target before the user uploads.
    # Ignored for multi-sheet Excel uploads that match SHEET_MAP — those
    # auto-route by sheet name regardless of what's selected here.
    # ---------------------------------------------------------
    target_table_pre = st.selectbox(
        "Choose Target Dataset",
        options=project_module.USER_EDITABLE_DATASETS,
        help=(
            "Pick the table this file should write to. "
            "Multi-sheet Excel files matching the project's SHEET_MAP "
            "auto-route by sheet name and ignore this selection."
        ),
        key=f"_target_table_pre_{upload_counter}",
    )

    # ---------------------------------------------------------
    # UNIFIED FILE UPLOAD
    # ---------------------------------------------------------
    uploaded_file = st.file_uploader(
        "Upload CSV or Excel File",
        type=["csv", "xlsx"],
        help="CSV files go to a single table. Excel files with matching "
             "sheet names are auto-split into multiple tables.",
        key=f"_file_uploader_{upload_counter}",
    )

    if uploaded_file is None:
        st.info("Upload a file to begin.")
        return

    file_name = uploaded_file.name.lower()
    is_excel = file_name.endswith(".xlsx")

    # ---------------------------------------------------------
    # Auto-detect: does this Excel match SHEET_MAP?
    # ---------------------------------------------------------
    detected_multi_sheet = False
    table_dfs: dict[str, pd.DataFrame] = {}

    if is_excel and sheet_map:
        try:
            from data_access.extract import read_excel_sheets

            header_rows = getattr(project_module, "SHEET_HEADER_ROWS", {})
            string_columns = getattr(project_module, "STRING_COLUMNS", {})
            row_filters = getattr(project_module, "ROW_FILTERS", {})
            table_dfs = read_excel_sheets(
                uploaded_file,
                sheet_map,
                header_rows=header_rows or None,
                string_columns=string_columns or None,
                row_filters=row_filters or None,
            )
            uploaded_file.seek(0)
            detected_multi_sheet = True
        except ValueError:
            uploaded_file.seek(0)
            detected_multi_sheet = False

    try:
        # =========================================================
        # PATH A: Multi-sheet (auto-detected)
        # =========================================================
        if detected_multi_sheet and table_dfs:
            st.success(
                f"Detected multi-sheet Excel — "
                f"{len(table_dfs)} sheet(s) matched to tables."
            )
            if target_table_pre:
                st.caption(
                    f"Note: pre-selected target `{target_table_pre}` was ignored — "
                    f"this upload was auto-routed by sheet name."
                )

            with st.expander("View sheet mapping"):
                for sheet_name, tbl_name in sheet_map.items():
                    status = "Matched" if tbl_name in table_dfs else "Not found"
                    st.caption(f"**{sheet_name}** -> {tbl_name} ({status})")

            # Load mode selector.
            any_merge = merge_keys and any(
                t in merge_keys for t in table_dfs
            )
            available_modes = list(LOAD_MODE_HELP.keys())
            if not any_merge:
                available_modes = [m for m in available_modes if m != "upsert_archive"]

            load_mode = st.selectbox(
                "Load Mode (applies to all sheets)",
                options=available_modes,
                index=available_modes.index("truncate_append") if "truncate_append" in available_modes else 0,
            )
            st.caption(LOAD_MODE_HELP[load_mode])

            # Validate and preview each sheet.
            all_valid = True
            for tbl_name, df in table_dfs.items():
                expected_schema = project_module.SCHEMA_MAP.get(tbl_name, {})

                # Case-insensitive column normalization — source files with
                # any casing (ENTITY_ID, entity_id, Entity_Id) are auto-renamed
                # to match the schema's canonical form before validation.
                if expected_schema:
                    df = normalize_columns_to_schema(df, expected_schema)
                    table_dfs[tbl_name] = df

                with st.expander(f"Preview: {tbl_name} ({len(df):,} rows)"):
                    _render_dataset_summary(df)
                    render_raw_preview(df, rows=8)
                    if expected_schema:
                        try:
                            validate_dataframe_columns(df, expected_schema)
                            st.success("Column validation passed.")
                        except Exception as exc:
                            st.error(f"Validation failed: {exc}")
                            all_valid = False

            if not all_valid:
                st.error("Fix validation errors above before saving.")
                return

            # Security check.
            for tbl in table_dfs:
                if not security.can_upload_dataset(selected_project_name, tbl):
                    st.error(f"You are not allowed to upload into '{tbl}'.")
                    st.stop()

            if st.button("Save All Sheets to Database"):
                with st.spinner("Saving all sheets to database..."):
                    for tbl, df in table_dfs.items():
                        summary = _save_single_table(
                            data_registry, project_module, tbl, df, load_mode,
                        )
                        if summary:
                            st.markdown(f"**{tbl}**")
                            _render_upsert_summary(summary)

                st.session_state["selected_dataset"] = list(table_dfs.keys())[0]
                st.session_state["_upload_counter"] = upload_counter + 1
                st.session_state["_ingest_message"] = {
                    "type": "success",
                    "text": (
                        f"All {len(table_dfs)} sheet(s) saved to "
                        f"{project_module.SCHEMA_NAME} using '{load_mode}'."
                    ),
                }
                st.rerun()

        # =========================================================
        # PATH B: Single-table (CSV, or Excel with no SHEET_MAP match)
        # =========================================================
        else:
            # Target was chosen up front via target_table_pre.
            target_table = target_table_pre

            # Resolve STRING_COLUMNS for this target so identifier columns
            # (PMOS, MCC, etc.) stay as text instead of being coerced to int —
            # which would strip leading zeros ("0211" → 211). Same helper
            # used by the multi-sheet path in data_access/extract.py.
            from data_access.extract import resolve_string_dtype

            string_columns = getattr(project_module, "STRING_COLUMNS", {})
            wanted_str = string_columns.get(target_table, [])

            dtype = None
            if wanted_str:
                if is_excel:
                    preview = pd.read_excel(uploaded_file, nrows=0)
                else:
                    preview = pd.read_csv(uploaded_file, nrows=0)
                uploaded_file.seek(0)
                dtype = resolve_string_dtype(preview.columns, wanted_str)

            # Read the file into a DataFrame with the resolved dtype.
            if is_excel:
                uploaded_df = pd.read_excel(uploaded_file, dtype=dtype)
            else:
                uploaded_df = pd.read_csv(uploaded_file, dtype=dtype)
            uploaded_file.seek(0)

            st.success(f"Loaded file: {uploaded_file.name}")
            _render_dataset_summary(uploaded_df)

            st.session_state["selected_dataset"] = target_table

            # Preview current data in the selected table.
            with st.expander(f"Preview current data in '{target_table}'"):
                try:
                    current_df = data_registry.get_asset(
                        schema_name=project_module.SCHEMA_NAME,
                        table_name=target_table,
                    )
                    if current_df.empty:
                        st.caption("Table is empty — no data ingested yet.")
                    else:
                        st.caption(f"{len(current_df):,} rows currently in database")
                        st.dataframe(current_df, use_container_width=True)
                except Exception:
                    st.caption("Table does not exist yet — it will be created on first save.")

            expected_schema = project_module.SCHEMA_MAP.get(target_table, {})

            # Load mode selector.
            available_modes = list(LOAD_MODE_HELP.keys())
            if not (merge_keys and target_table in merge_keys):
                available_modes = [m for m in available_modes if m != "upsert_archive"]

            load_mode = st.selectbox(
                "Load Mode",
                options=available_modes,
                index=available_modes.index("truncate_append") if "truncate_append" in available_modes else 0,
            )
            st.caption(LOAD_MODE_HELP[load_mode])

            if load_mode == "upsert_archive" and merge_keys:
                key_col = merge_keys.get(target_table, "N/A")
                st.info(f"Upsert key column: **{key_col}**")

            # Case-insensitive column normalization before validation —
            # source files with any casing auto-rename to canonical schema names.
            if expected_schema:
                uploaded_df = normalize_columns_to_schema(uploaded_df, expected_schema)

            # Validate.
            st.markdown("#### Validation")
            validate_dataframe_columns(uploaded_df, expected_schema)
            st.success("Column validation passed.")

            # Preview uploaded data.
            st.markdown("#### Uploaded Data Preview")
            render_raw_preview(uploaded_df, rows=12)

            # Security check.
            if not security.can_upload_dataset(selected_project_name, target_table):
                st.error("You are not allowed to upload data into this dataset.")
                st.stop()

            # Save button.
            if st.button(f"Save '{target_table}' to Database"):
                with st.spinner(f"Saving '{target_table}' to database..."):
                    summary = _save_single_table(
                        data_registry, project_module,
                        target_table, uploaded_df, load_mode,
                    )

                st.session_state["selected_dataset"] = target_table
                st.session_state["_upload_counter"] = upload_counter + 1
                st.session_state["_ingest_message"] = {
                    "type": "success",
                    "text": (
                        f"Data saved to {project_module.SCHEMA_NAME}.{target_table} "
                        f"using load mode '{load_mode}'."
                    ),
                }

                st.rerun()

    except Exception as exc:
        show_error(exc)
