# ---------------------------------------------------------
# components/data_editor.py
# ---------------------------------------------------------
"""
Purpose:
    Reusable in-app editing component using Streamlit's data editor.

Design:
    - Renders an interactive data editor with add/delete row support.
    - Displays a live change summary comparing the current state to the
      original loaded state (rows added, deleted, modified).
    - Returns the validated, edited DataFrame when the user confirms a save.
    - Returns None while the user is still editing or if validation fails.

Contract:
    - Caller is responsible for loading the DataFrame from the database.
    - Caller is responsible for persisting the returned DataFrame.
    - Caller is responsible for discard/cancel behavior and session cleanup.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from core.validators import validate_dataframe_columns
from core.exceptions import SchemaValidationError


# Columns that are stamped automatically by DataRegistry.save_asset().
# They are displayed as read-only so users do not accidentally modify them.
_SYSTEM_COLUMNS: frozenset[str] = frozenset({"updated_at"})


def _build_column_config(
    df: pd.DataFrame,
    schema: dict[str, str],
    enrichment_columns: dict[str, str] | None = None,
    column_dropdowns: dict[str, list] | None = None,
    editable_columns: list[str] | None = None,
) -> dict | None:
    """
    Build the column_config dict for st.data_editor.

    If editable_columns is provided (whitelist mode):
        - Only those columns + dropdown enrichment columns are editable.
        - Everything else is locked.

    If editable_columns is None (no whitelist):
        - System columns are locked.
        - Unknown columns are locked.
        - Everything else is editable.

    Dropdown enrichment columns are always editable regardless of the whitelist.

    Returns None if no overrides are needed (cleaner than passing an empty dict).
    """
    config: dict = {}
    dropdowns = column_dropdowns or {}
    editable = set(editable_columns) if editable_columns else None

    for col in df.columns:
        if col in _SYSTEM_COLUMNS:
            config[col] = st.column_config.Column(
                label=f"{col} (auto)",
                disabled=True,
            )
        elif col in dropdowns:
            # Dropdown enrichment columns are always editable.
            config[col] = st.column_config.SelectboxColumn(
                label=col,
                options=dropdowns[col],
                required=False,
            )
        elif editable is not None and col not in editable:
            # Whitelist provided: lock anything not in the list.
            config[col] = st.column_config.Column(disabled=True)
        elif editable is None:
            # No whitelist provided: lock everything by default.
            config[col] = st.column_config.Column(disabled=True)

    return config if config else None


def _compute_change_summary(original: pd.DataFrame, edited: pd.DataFrame) -> dict:
    """
    Compute a lightweight change summary between the original and edited DataFrames.

    Approach:
        - Row additions/deletions derived from length difference.
        - Modifications counted across the overlapping row range.
        - No row-identity matching (e.g., by primary key). Positional only.

    Returns
    -------
    dict with keys: rows_added, rows_deleted, rows_modified, has_changes.
    """
    orig_len = len(original)
    edit_len = len(edited)

    rows_added = max(0, edit_len - orig_len)
    rows_deleted = max(0, orig_len - edit_len)

    rows_modified = 0
    min_rows = min(orig_len, edit_len)

    if min_rows > 0:
        try:
            orig_slice = original.iloc[:min_rows].reset_index(drop=True)
            edit_slice = edited.iloc[:min_rows].reset_index(drop=True)

            # Compare only columns present in both (ignores columns added mid-session).
            common_cols = [c for c in orig_slice.columns if c in edit_slice.columns]
            # Fill NaN with sentinel before comparing — NaN != NaN in IEEE,
            # which would flag unchanged rows as modified.
            sentinel = "__NA_SENTINEL__"
            diff_mask = ~(
                orig_slice[common_cols].fillna(sentinel)
                .eq(edit_slice[common_cols].fillna(sentinel))
                .all(axis=1)
            )
            rows_modified = int(diff_mask.sum())
        except Exception:
            rows_modified = 0

    return {
        "rows_added": rows_added,
        "rows_deleted": rows_deleted,
        "rows_modified": rows_modified,
        "has_changes": rows_added > 0 or rows_deleted > 0 or rows_modified > 0,
    }


def data_editor_component(
    df: pd.DataFrame,
    schema: dict[str, str],
    dataset_name: str,
    enrichment_columns: dict[str, str] | None = None,
    column_dropdowns: dict[str, list] | None = None,
    editable_columns: list[str] | None = None,
) -> pd.DataFrame | None:
    """
    Render an interactive, governed data editor for a single dataset.

    Features
    --------
    - Row addition and deletion via num_rows="dynamic".
    - System columns (e.g., updated_at) rendered as read-only.
    - Enrichment columns with dropdown options render as validated selectboxes.
    - Columns absent from both schema and enrichment config are locked.
    - Live metrics bar showing original vs current row/column counts.
    - Live change summary (rows added / deleted / modified).
    - Schema validation before returning the edited DataFrame.

    Parameters
    ----------
    df : pd.DataFrame
        The DataFrame to edit. Should be the version loaded from the database
        at the start of the current edit session (provided by the workflow).

    schema : dict[str, str]
        Column schema definition from the project config (column_name -> dtype).
        Used to lock non-schema columns and validate the edited result.

    dataset_name : str
        Logical name of the dataset (e.g., "entities_raw"). Used as a stable
        component of session state keys so the editor is stateful across reruns.

    enrichment_columns : dict[str, str] | None
        Columns added post-ingestion (e.g., {"course": "object"}).
        These are editable but excluded from schema validation.

    column_dropdowns : dict[str, list] | None
        Maps column names to valid dropdown options for that column.
        Columns listed here render as SelectboxColumn in the editor.

    Returns
    -------
    pd.DataFrame | None
        Returns the validated edited DataFrame when the user clicks Save and
        the edited data passes schema validation.
        Returns None in all other cases (still editing, validation failed).

    Notes
    -----
    - The caller is responsible for persisting the returned DataFrame
      (typically via DataRegistry.save_asset with load_mode="replace").
    - The caller is responsible for clearing session state after a save or discard.
    - On save, this component clears its own internal original-snapshot key so
      the next edit session starts with a clean baseline.
    """
    original_key = f"_editor_original_{dataset_name}"

    # Snapshot the original on first render of this edit session.
    # This baseline is used for change detection throughout the session.
    if original_key not in st.session_state:
        st.session_state[original_key] = df.copy()

    original_df: pd.DataFrame = st.session_state[original_key]

    # ---------------------------------------------------------
    # Interactive data editor
    # num_rows="dynamic" enables the built-in add/delete row controls.
    # The key keeps the widget stateful across Streamlit reruns.
    # ---------------------------------------------------------
    col_config = _build_column_config(
        df, schema, enrichment_columns, column_dropdowns, editable_columns,
    )

    edited_df: pd.DataFrame = st.data_editor(
        df,
        num_rows="dynamic",
        use_container_width=True,
        column_config=col_config,
        key=f"_data_editor_widget_{dataset_name}",
    )

    # ---------------------------------------------------------
    # Metrics bar
    # Rendered after the editor so row counts reflect the current edited state.
    # ---------------------------------------------------------
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Original Rows", f"{len(original_df):,}")

    with col2:
        delta = len(edited_df) - len(original_df)
        st.metric(
            "Current Rows",
            f"{len(edited_df):,}",
            delta=delta if delta != 0 else None,
        )

    with col3:
        st.metric("Columns", f"{len(edited_df.columns):,}")

    # ---------------------------------------------------------
    # Change summary
    # ---------------------------------------------------------
    changes = _compute_change_summary(original_df, edited_df)

    if changes["has_changes"]:
        parts = []
        if changes["rows_added"]:
            parts.append(f"+{changes['rows_added']} row(s) added")
        if changes["rows_deleted"]:
            parts.append(f"-{changes['rows_deleted']} row(s) deleted")
        if changes["rows_modified"]:
            parts.append(f"~{changes['rows_modified']} row(s) modified")
        st.info(f"Pending changes: {', '.join(parts)}")
    else:
        st.caption("No changes detected since this dataset was loaded.")

    # ---------------------------------------------------------
    # Save button
    # ---------------------------------------------------------
    if st.button(
        f"Save Changes to '{dataset_name}'",
        use_container_width=True,
    ):
        # Guard: prevent accidentally wiping a populated table.
        if edited_df.empty and not original_df.empty:
            st.error(
                "The edited dataset has no rows. "
                "To intentionally clear a table, use the Ingest workflow "
                "with 'truncate_append' mode instead."
            )
            return None

        # Validate: strip system columns and enrichment columns before
        # comparing against the schema. Neither set is part of SCHEMA_MAP.
        if schema:
            cols_to_strip = _SYSTEM_COLUMNS | set(
                (enrichment_columns or {}).keys()
            )
            validate_target = edited_df.drop(
                columns=[c for c in cols_to_strip if c in edited_df.columns],
                errors="ignore",
            )
            try:
                validate_dataframe_columns(validate_target, schema)
            except SchemaValidationError as exc:
                st.error(f"Schema validation failed: {exc}")
                return None

        # Clear the original snapshot — this edit session is complete.
        # The caller is responsible for clearing the widget and workflow state.
        st.session_state.pop(original_key, None)

        return edited_df

    return None
