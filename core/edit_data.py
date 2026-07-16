# ---------------------------------------------------------
"""
Edit Data logic, independent of any UI.

Extracted from components/data_editor.py during the Dash port for the same
reason core/dashboard_data.py was: both front-ends must apply the same rules
about what may be edited and what counts as a change. A second copy would be a
governance bug waiting to happen — a column editable in one UI and locked in
the other is a permissions difference, not a cosmetic one.

What stays out of here: how a locked column is *rendered*. Streamlit expresses
that with st.column_config, Dash with AG Grid columnDefs. Those are genuinely
different and each UI keeps its own. Only the decision is shared.
"""
# ---------------------------------------------------------

from __future__ import annotations

import pandas as pd

from core.validators import validate_dataframe_columns


# Columns stamped automatically by DataRegistry.save_asset(). Never editable —
# a user-supplied updated_at would be overwritten on save anyway.
SYSTEM_COLUMNS: frozenset[str] = frozenset({"updated_at"})


def resolve_editable_columns(
    columns,
    column_dropdowns: dict[str, list] | None = None,
    editable_columns: list[str] | None = None,
) -> set[str]:
    """
    Decide which columns a user may edit.

    The rules, in order:
        1. System columns are never editable.
        2. Columns with configured dropdowns are always editable — the dropdown
           constrains the value, so the edit is safe by construction.
        3. With an editable_columns whitelist, only listed columns are editable.
        4. With no whitelist, nothing is editable.

    Rule 4 is the important one: absent configuration, this locks down rather
    than opening up. A project that forgets to declare EDITABLE_COLUMNS gets a
    read-only grid, not an editable database.

    Matching is case-sensitive, against the column names as they exist in the
    DataFrame — the same way the Streamlit editor has always compared them.

    Parameters
    ----------
    columns
        The DataFrame's column names.
    column_dropdowns
        {column: [options]} from the project's COLUMN_DROPDOWNS.
    editable_columns
        The project's EDITABLE_COLUMNS entry for this table, or None. An empty
        list is treated as "no whitelist", matching the original behavior.

    Returns
    -------
    set[str]
        The columns that may be edited.
    """
    dropdowns = column_dropdowns or {}
    whitelist = set(editable_columns) if editable_columns else None

    editable: set[str] = set()
    for col in columns:
        if col in SYSTEM_COLUMNS:
            continue
        if col in dropdowns:
            editable.add(col)
            continue
        if whitelist is None:
            continue
        if col in whitelist:
            editable.add(col)
    return editable


def compute_change_summary(original: pd.DataFrame, edited: pd.DataFrame) -> dict:
    """
    Compute a lightweight change summary between the original and edited frames.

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


def validate_edited_frame(
    edited: pd.DataFrame,
    schema: dict[str, str],
    enrichment_columns: dict[str, str] | None = None,
) -> None:
    """
    Validate an edited frame against the table's schema.

    System and enrichment columns are stripped before comparing: neither is
    part of SCHEMA_MAP, so leaving them in would fail validation for columns
    that are supposed to be there.

    Raises
    ------
    SchemaValidationError
        If the edited frame's columns do not match the schema.
    """
    if not schema:
        return

    cols_to_strip = SYSTEM_COLUMNS | set((enrichment_columns or {}).keys())
    target = edited.drop(
        columns=[c for c in cols_to_strip if c in edited.columns],
        errors="ignore",
    )
    validate_dataframe_columns(target, schema)
