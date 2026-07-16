# ---------------------------------------------------------
"""
Reusable validation helpers.

These are generic because they can validate any project's configuration
or any uploaded DataFrame against any schema definition.

Core folder is the bottom of the dependency graph. Nothing else in the app
is allowed to import into it and it can import from services/data_access,
workflows/, projects/, or components/.
"""
# ---------------------------------------------------------


import pandas as pd
from core.exceptions import ProjectConfigError, SchemaValidationError


def validate_project_module(project_name: str, project_module) -> None:
    """
    Validate that a project config module exposes the required attributes.

    Modify the required_attrs list if your platform contract grows over time.
    """
    required_attrs = [
        "DISPLAY_NAME",
        "SCHEMA_NAME",
        "AVAILABLE_TASKS",
        "USER_EDITABLE_DATASETS",
        "SCHEMA_MAP",
        "TRANSFORMATION_PIPELINES",
    ]

    for attr in required_attrs:
        if not hasattr(project_module, attr):
            raise ProjectConfigError(
                f"Project '{project_name}' is missing required config attribute: {attr}"
            )


def normalize_columns_to_schema(
    df: pd.DataFrame,
    expected_schema: dict[str, str],
) -> pd.DataFrame:
    """
    Rename DataFrame columns to match the expected schema using
    case-insensitive matching.

    For each schema column, finds the first matching df column regardless
    of case and renames it to the canonical schema name. Columns in df
    that don't have a schema match are passed through unchanged (and will
    be caught by validation later if they're unexpected).

    Parameters
    ----------
    df : DataFrame
        Uploaded DataFrame, potentially with varying column casing.
    expected_schema : dict
        Canonical column names expected by the target table.

    Returns
    -------
    DataFrame
        Copy of df with columns renamed to canonical schema form where matches exist.

    Example
    -------
    Schema expects:  {"entity_id": "int64", "entity_name": "object"}
    Uploaded df has: columns ["ENTITY_ID", "Entity_Name", "extra"]
    Result df has:   columns ["entity_id", "entity_name", "extra"]
    """
    if df.empty and not df.columns.any():
        return df

    df = df.copy()

    # Build a case-insensitive lookup of actual columns.
    df_lookup = {col.lower(): col for col in df.columns}

    rename_map: dict[str, str] = {}
    for canonical in expected_schema.keys():
        canonical_lower = canonical.lower()
        if canonical_lower in df_lookup:
            actual = df_lookup[canonical_lower]
            if actual != canonical:
                rename_map[actual] = canonical

    return df.rename(columns=rename_map) if rename_map else df


def validate_dataframe_columns(
    df: pd.DataFrame,
    expected_schema: dict[str, str],
) -> None:
    """
    Validate that a DataFrame contains exactly the expected columns.

    This version is strict — call normalize_columns_to_schema() first
    if the source data might have case variations that should be
    auto-corrected (e.g., "ENTITY_ID" -> "entity_id").

    Raises SchemaValidationError if:
    - Any required column is missing
    - Any unexpected column is present
    """
    expected_columns = list(expected_schema.keys())
    actual_columns = list(df.columns)

    missing = [col for col in expected_columns if col not in actual_columns]
    extra = [col for col in actual_columns if col not in expected_columns]

    if missing:
        raise SchemaValidationError(f"Missing required columns: {missing}")

    if extra:
        raise SchemaValidationError(f"Unexpected columns: {extra}")
