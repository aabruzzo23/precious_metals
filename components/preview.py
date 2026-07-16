# ---------------------------------------------------------
# components/preview.py
# ---------------------------------------------------------

"""
Purpose:
    Shared helpers for previewing data in the Streamlit UI.

Why this file exists:
    Data previews are common in ingest/edit flows, so it is better
    to keep them in one reusable place instead of rewriting st.dataframe(...)
    throughout the app.
"""

import pandas as pd
import streamlit as st


def render_raw_preview(df: pd.DataFrame, rows: int = 10) -> None:
    """
    Display a simple preview of a DataFrame.

    Parameters
    ----------
    df : pandas.DataFrame
        Data to preview.

    rows : int
        Number of rows to display from the top of the DataFrame.
    """

    st.write("Preview:")
    st.dataframe(df.head(rows), use_container_width=True)


def render_schema_summary(df: pd.DataFrame) -> None:
    """
    Display a quick summary of DataFrame column names and dtypes.

    Why this is useful:
        Users often want to confirm the incoming file structure
        before saving it to the database.
    """

    # Build a small helper DataFrame showing column metadata.
    schema_df = pd.DataFrame(
        {
            "column_name": df.columns,
            "dtype": [str(dtype) for dtype in df.dtypes],
        }
    )

    st.write("Schema Summary:")
    st.dataframe(schema_df, use_container_width=True)


def render_shape_summary(df: pd.DataFrame) -> None:
    """
    Display row/column counts for the DataFrame.
    """

    st.caption(f"Rows: {df.shape[0]:,} | Columns: {df.shape[1]:,}")