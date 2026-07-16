
# ---------------------------------------------------------
"""
Reusable generic transform functions operating on a df.

These should be small, composable helpers that work across many projects.
Avoid putting business-specific logic here.
"""
# ---------------------------------------------------------

import pandas as pd


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Standardize column names to a predictable format.

    Good default pattern:
    - strip whitespace
    - lowercase
    - replace spaces with underscores

    Modify this if your organization prefers:
    - camelCase
    - PascalCase
    - removing special characters
    """
    df = df.copy()
    df.columns = (
        df.columns
        .str.strip()
        .str.lower()
        .str.replace(" ", "_", regex=False)
    )
    return df


def rename_columns(df: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    """
    Rename incoming columns to platform/governed names.

    mapping example:
    {
        "raw emp id": "employee_id",
        "emp name": "employee_name",
    }
    """
    df = df.copy()
    return df.rename(columns=mapping)


def cast_columns(
    df: pd.DataFrame,
    date_columns: list[str] | None = None,
    numeric_columns: list[str] | None = None,
) -> pd.DataFrame:
    """
    Cast selected columns to dates/numbers.

    Modify or expand this if you need:
    - booleans
    - integers
    - strings
    - custom parsing rules
    """
    df = df.copy()

    for col in date_columns or []:
        df[col] = pd.to_datetime(df[col], errors="coerce").dt.date

    for col in numeric_columns or []:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


def select_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """
    Keep only the requested columns in the requested order.
    """
    df = df.copy()
    return df[columns]